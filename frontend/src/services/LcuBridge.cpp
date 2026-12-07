#include "LcuBridge.h"
#include "LcuTranslator.h"

#include <QDebug>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QSslError>
#include <QUrl>

#ifdef Q_OS_WIN
#include <windows.h>
#include <tlhelp32.h>
#endif

namespace {
constexpr int kDiscoveryIntervalMs = 2500;
constexpr int kPhasePollIntervalMs = 1500;
constexpr int kChampSelectPollIntervalMs = 700;
constexpr int kRequestTimeoutMs = 2500;
} // namespace

LcuBridge::LcuBridge(QObject *parent) : ILcuBridge(parent)
{
    m_discoveryTimer.setInterval(kDiscoveryIntervalMs);
    connect(&m_discoveryTimer, &QTimer::timeout, this, &LcuBridge::tryDiscover);

    m_phaseTimer.setInterval(kPhasePollIntervalMs);
    connect(&m_phaseTimer, &QTimer::timeout, this, &LcuBridge::pollGameflowPhase);

    m_champSelectTimer.setInterval(kChampSelectPollIntervalMs);
    connect(&m_champSelectTimer, &QTimer::timeout, this, &LcuBridge::pollChampSelect);
}

void LcuBridge::start()
{
    if (m_running)
        return;
    m_running = true;
    tryDiscover();
    if (m_port == 0)
        m_discoveryTimer.start();
}

void LcuBridge::stop()
{
    m_running = false;
    m_discoveryTimer.stop();
    m_phaseTimer.stop();
    m_champSelectTimer.stop();
    m_port = 0;
    m_authHeader.clear();
    m_lastEmittedDraft.clear();
    setState(State::Disconnected);
}

void LcuBridge::setChampionIdMap(const QHash<int, QString> &idMap)
{
    m_champIdMap = idMap;
    // Força reemissão caso já esteja em ChampSelect com IDs numéricos pendentes.
    if (m_state == State::ChampSelect) {
        m_lastEmittedDraft.clear();
        pollChampSelect();
    }
}

void LcuBridge::setState(State s)
{
    if (m_state == s)
        return;
    m_state = s;
    emit stateChanged(s);
}

void LcuBridge::handleConnectionLost()
{
    m_phaseTimer.stop();
    m_champSelectTimer.stop();
    m_phaseInFlight = false;
    m_champSelectInFlight = false;
    m_emittedEndOfGame = false;
    m_port = 0;
    m_authHeader.clear();
    m_lastEmittedDraft.clear();
    setState(State::Disconnected);
    if (m_running && !m_discoveryTimer.isActive())
        m_discoveryTimer.start();
}

void LcuBridge::tryDiscover()
{
    if (!m_running)
        return;
    const LockfileCreds creds = readLockfile();
    if (!creds.valid())
        return;

    m_port = creds.port;
    m_protocol = creds.protocol.isEmpty() ? QStringLiteral("https") : creds.protocol;
    const QByteArray rawAuth = "riot:" + creds.password.toUtf8();
    m_authHeader = "Basic " + rawAuth.toBase64();

    m_discoveryTimer.stop();
    qInfo() << "[LCU] Lockfile detectado na porta" << m_port << "(modo somente leitura).";
    pollGameflowPhase();
    m_phaseTimer.start();
}

QNetworkReply *LcuBridge::lcuGet(const QString &path)
{
    QUrl url;
    url.setScheme(m_protocol);
    url.setHost(QStringLiteral("127.0.0.1"));
    url.setPort(m_port);
    url.setPath(path);

    QNetworkRequest req(url);
    req.setTransferTimeout(kRequestTimeoutMs);
    req.setRawHeader("Authorization", m_authHeader);
    req.setRawHeader("Accept", "application/json");

    QNetworkReply *reply = m_net.get(req);
    // O cliente local da Riot usa certificado autoassinado EXCLUSIVAMENTE em 127.0.0.1.
    connect(reply, &QNetworkReply::sslErrors, reply, [reply](const QList<QSslError> &) {
        if (reply->url().host() == QLatin1String("127.0.0.1"))
            reply->ignoreSslErrors();
    });
    return reply;
}

void LcuBridge::pollGameflowPhase()
{
    if (!m_running || m_port == 0 || m_phaseInFlight)
        return;
    m_phaseInFlight = true;

    QNetworkReply *reply = lcuGet(QStringLiteral("/lol-gameflow/v1/gameflow-phase"));
    connect(reply, &QNetworkReply::finished, this, [this, reply] {
        m_phaseInFlight = false;
        reply->deleteLater();
        if (!m_running)
            return;

        if (reply->error() != QNetworkReply::NoError) {
            const int status = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
            // 404 pode ocorrer durante inicialização do cliente; erro de rede indica cliente fechado.
            if (status == 0)
                handleConnectionLost();
            return;
        }

        const QString phase = QString::fromUtf8(reply->readAll()).trimmed().remove('"');
        if (phase == QLatin1String("ChampSelect")) {
            m_emittedEndOfGame = false;
            setState(State::ChampSelect);
            if (!m_champSelectTimer.isActive()) {
                pollChampSelect();
                m_champSelectTimer.start();
            }
        } else if (phase == QLatin1String("InProgress") || phase == QLatin1String("Reconnect")) {
            m_champSelectTimer.stop();
            m_lastEmittedDraft.clear();
            m_emittedEndOfGame = false;
            setState(State::InGame);
        } else if (phase == QLatin1String("EndOfGame")
                   || phase == QLatin1String("PreEndOfGame")
                   || phase == QLatin1String("WaitingForStats")) {
            m_champSelectTimer.stop();
            m_lastEmittedDraft.clear();
            setState(State::EndOfGame);
            if (!m_emittedEndOfGame) {
                m_emittedEndOfGame = true;
                emit gameEnded();
            }
        } else {
            m_champSelectTimer.stop();
            m_lastEmittedDraft.clear();
            m_emittedEndOfGame = false;
            setState(State::Connected);
        }
    });
}

void LcuBridge::pollChampSelect()
{
    if (!m_running || m_port == 0 || m_champSelectInFlight || m_state != State::ChampSelect)
        return;
    m_champSelectInFlight = true;

    QNetworkReply *reply = lcuGet(QStringLiteral("/lol-champ-select/v1/session"));
    connect(reply, &QNetworkReply::finished, this, [this, reply] {
        m_champSelectInFlight = false;
        reply->deleteLater();
        if (!m_running || m_state != State::ChampSelect)
            return;

        if (reply->error() != QNetworkReply::NoError) {
            const int status = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
            if (status == 0)
                handleConnectionLost();
            return;
        }

        const QJsonDocument doc = QJsonDocument::fromJson(reply->readAll());
        if (!doc.isObject())
            return;

        const QVariantMap translated = LcuTranslator::translateChampSelect(doc.object(), m_champIdMap);

        // Compara estrutura (bans/picks/fase/step) para evitar reanálises desnecessárias a cada 700ms.
        auto draftKey = [](const QVariantMap &m) {
            QVariantMap k = m;
            k.remove(QStringLiteral("timer"));
            return k;
        };
        const bool structureChanged = (draftKey(translated) != draftKey(m_lastEmittedDraft));
        const int prevTimer = m_lastEmittedDraft.value(QStringLiteral("timer")).toInt();
        const int curTimer = translated.value(QStringLiteral("timer")).toInt();

        if (structureChanged || qAbs(curTimer - prevTimer) >= 2 || m_lastEmittedDraft.isEmpty()) {
            m_lastEmittedDraft = translated;
            emit champSelectUpdated(translated);
        }
    });
}

QString LcuBridge::findLockfilePath()
{
    // 1) Override explícito via variável de ambiente
    const QString envLock = qEnvironmentVariable("LIDER_LOL_LOCKFILE").trimmed();
    if (!envLock.isEmpty() && QFileInfo::exists(envLock))
        return envLock;
    const QString envDir = qEnvironmentVariable("LIDER_LOL_DIR").trimmed();
    if (!envDir.isEmpty()) {
        const QString cand = QDir(envDir).filePath(QStringLiteral("lockfile"));
        if (QFileInfo::exists(cand))
            return cand;
    }

#ifdef Q_OS_WIN
    // 2) Detecta a pasta real do processo LeagueClientUx.exe em execução
    HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (snap != INVALID_HANDLE_VALUE) {
        PROCESSENTRY32W pe{};
        pe.dwSize = sizeof(pe);
        if (Process32FirstW(snap, &pe)) {
            do {
                if (_wcsicmp(pe.szExeFile, L"LeagueClientUx.exe") == 0) {
                    HANDLE proc = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pe.th32ProcessID);
                    if (proc) {
                        wchar_t exePath[MAX_PATH * 2]{};
                        DWORD len = sizeof(exePath) / sizeof(wchar_t);
                        if (QueryFullProcessImageNameW(proc, 0, exePath, &len)) {
                            const QFileInfo fi(QString::fromWCharArray(exePath, static_cast<int>(len)));
                            const QString cand = fi.dir().filePath(QStringLiteral("lockfile"));
                            if (QFileInfo::exists(cand)) {
                                CloseHandle(proc);
                                CloseHandle(snap);
                                return cand;
                            }
                        }
                        CloseHandle(proc);
                    }
                }
            } while (Process32NextW(snap, &pe));
        }
        CloseHandle(snap);
    }
#endif

    // 3) Caminhos padrão de instalação do League of Legends
    const QStringList candidates = {
        QStringLiteral("C:/Riot Games/League of Legends/lockfile"),
        QStringLiteral("D:/Riot Games/League of Legends/lockfile"),
        QStringLiteral("E:/Riot Games/League of Legends/lockfile"),
        QStringLiteral("C:/Program Files/Riot Games/League of Legends/lockfile"),
    };
    for (const QString &cand : candidates) {
        if (QFileInfo::exists(cand))
            return cand;
    }
    return {};
}

QString LcuBridge::readSharedFile(const QString &path)
{
#ifdef Q_OS_WIN
    // O cliente do LoL mantém o lockfile aberto para escrita; precisamos abrir com FILE_SHARE_WRITE.
    const std::wstring wpath = QDir::toNativeSeparators(path).toStdWString();
    HANDLE h = CreateFileW(wpath.c_str(),
                           GENERIC_READ,
                           FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                           nullptr,
                           OPEN_EXISTING,
                           FILE_ATTRIBUTE_NORMAL,
                           nullptr);
    if (h == INVALID_HANDLE_VALUE)
        return {};
    char buf[512]{};
    DWORD readBytes = 0;
    const BOOL ok = ReadFile(h, buf, sizeof(buf) - 1, &readBytes, nullptr);
    CloseHandle(h);
    if (!ok || readBytes == 0)
        return {};
    return QString::fromUtf8(buf, static_cast<int>(readBytes)).trimmed();
#else
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly))
        return {};
    return QString::fromUtf8(f.readAll()).trimmed();
#endif
}

LcuBridge::LockfileCreds LcuBridge::readLockfile()
{
    const QString path = findLockfilePath();
    if (path.isEmpty())
        return {};
    const QString content = readSharedFile(path);
    // Formato: LeagueClient:<pid>:<port>:<password>:<protocol>
    const QStringList parts = content.split(QLatin1Char(':'));
    if (parts.size() < 5)
        return {};
    bool ok = false;
    const int port = parts[2].toInt(&ok);
    if (!ok || port <= 0)
        return {};
    return LockfileCreds{port, parts[3], parts[4]};
}
