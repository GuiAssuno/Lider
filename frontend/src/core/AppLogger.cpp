#include "AppLogger.h"

#include <QClipboard>
#include <QCoreApplication>
#include <QDateTime>
#include <QDesktopServices>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QGuiApplication>
#include <QMetaObject>
#include <QRegularExpression>
#include <QStandardPaths>
#include <QTextStream>
#include <QUrl>
#include <cstdio>

#ifdef Q_OS_WIN
#include <windows.h>
#endif

namespace {
constexpr int kMaxEntries = 300;
constexpr qint64 kMaxLogFileBytes = 2 * 1024 * 1024;   // 2 MB

AppLogger *g_instance = nullptr;
QtMessageHandler g_previousHandler = nullptr;

#ifdef Q_OS_WIN
wchar_t g_crashLogPath[MAX_PATH] = {};

void writeRawCrash(HANDLE file, const char *text)
{
    if (file == INVALID_HANDLE_VALUE || !text)
        return;
    DWORD written = 0;
    WriteFile(file, text, static_cast<DWORD>(std::strlen(text)), &written, nullptr);
}

void formatAddressModule(void *addr, char *buf, size_t bufSize)
{
    HMODULE mod = nullptr;
    if (GetModuleHandleExW(
            GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
            reinterpret_cast<LPCWSTR>(addr), &mod) &&
        mod) {
        char modPath[MAX_PATH] = {};
        if (GetModuleFileNameA(mod, modPath, MAX_PATH) > 0) {
            const char *base = std::strrchr(modPath, '\\');
            const char *name = base ? (base + 1) : modPath;
            const auto offset = reinterpret_cast<uintptr_t>(addr) - reinterpret_cast<uintptr_t>(mod);
            std::snprintf(buf, bufSize, "%s+0x%llX (0x%p)", name,
                          static_cast<unsigned long long>(offset), addr);
            return;
        }
    }
    std::snprintf(buf, bufSize, "0x%p", addr);
}

LONG WINAPI winUnhandledExceptionFilter(EXCEPTION_POINTERS *info)
{
    if (g_crashLogPath[0] == L'\0')
        return EXCEPTION_CONTINUE_SEARCH;

    HANDLE f = CreateFileW(g_crashLogPath, FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE,
                           nullptr, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (f != INVALID_HANDLE_VALUE) {
        SYSTEMTIME st{};
        GetLocalTime(&st);
        char line[512];
        const DWORD code = info && info->ExceptionRecord ? info->ExceptionRecord->ExceptionCode : 0;
        void *addr = info && info->ExceptionRecord ? info->ExceptionRecord->ExceptionAddress : nullptr;

        char addrInfo[320];
        formatAddressModule(addr, addrInfo, sizeof(addrInfo));
        std::snprintf(line, sizeof(line),
                      "\r\n[%04u-%02u-%02u %02u:%02u:%02u] [CRASH] Excecao nao tratada 0x%08lX em %s\r\n",
                      st.wYear, st.wMonth, st.wDay, st.wHour, st.wMinute, st.wSecond,
                      static_cast<unsigned long>(code), addrInfo);
        writeRawCrash(f, line);

        void *frames[24] = {};
        const USHORT captured = CaptureStackBackTrace(0, 24, frames, nullptr);
        for (USHORT i = 0; i < captured; ++i) {
            formatAddressModule(frames[i], addrInfo, sizeof(addrInfo));
            std::snprintf(line, sizeof(line), "  #%02u %s\r\n", static_cast<unsigned>(i), addrInfo);
            writeRawCrash(f, line);
        }
        FlushFileBuffers(f);
        CloseHandle(f);
    }
    return EXCEPTION_CONTINUE_SEARCH;
}
#endif
}

AppLogger::AppLogger(QObject *parent)
    : QObject(parent)
{
    const QString baseDir = QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation);
    m_logDirPath = QDir(baseDir).filePath(QStringLiteral("logs"));
    m_logFilePath = QDir(m_logDirPath).filePath(QStringLiteral("lider.log"));
}

AppLogger::~AppLogger()
{
    if (m_installed && g_instance == this) {
        qInstallMessageHandler(g_previousHandler);
        g_instance = nullptr;
    }
}

void AppLogger::install()
{
    if (m_installed)
        return;

    QDir().mkpath(m_logDirPath);

    // Rotacao simples se lider.log passar de 2 MB.
    QFileInfo fi(m_logFilePath);
    if (fi.exists() && fi.size() > kMaxLogFileBytes) {
        const QString prevPath = QDir(m_logDirPath).filePath(QStringLiteral("lider.prev.log"));
        QFile::remove(prevPath);
        QFile::rename(m_logFilePath, prevPath);
    }

#ifdef Q_OS_WIN
    const QString nativePath = QDir::toNativeSeparators(m_logFilePath);
    const std::wstring wide = nativePath.toStdWString();
    if (wide.size() < MAX_PATH) {
        std::wcsncpy(g_crashLogPath, wide.c_str(), MAX_PATH - 1);
        g_crashLogPath[MAX_PATH - 1] = L'\0';
        SetUnhandledExceptionFilter(winUnhandledExceptionFilter);
    }
#endif

    g_instance = this;
    g_previousHandler = qInstallMessageHandler(&AppLogger::qtMessageHandler);
    m_installed = true;

    appendEntry(QStringLiteral("info"), QStringLiteral("app"),
                QStringLiteral("=== LÍDER Launcher v%1 iniciado (logs em %2) ===")
                    .arg(QCoreApplication::applicationVersion(), QDir::toNativeSeparators(m_logFilePath)));
}

void AppLogger::qtMessageHandler(QtMsgType type, const QMessageLogContext &ctx, const QString &msg)
{
    QString level;
    switch (type) {
    case QtDebugMsg:    level = QStringLiteral("debug"); break;
    case QtInfoMsg:     level = QStringLiteral("info"); break;
    case QtWarningMsg:  level = QStringLiteral("warn"); break;
    case QtCriticalMsg: level = QStringLiteral("error"); break;
    case QtFatalMsg:    level = QStringLiteral("error"); break;
    }

    const QString category = ctx.category ? QString::fromUtf8(ctx.category) : QStringLiteral("qt");
    QString text = msg;
    if (ctx.file && ctx.line > 0 && (type == QtWarningMsg || type == QtCriticalMsg || type == QtFatalMsg)) {
        text += QStringLiteral(" (%1:%2)").arg(QFileInfo(QString::fromUtf8(ctx.file)).fileName()).arg(ctx.line);
    }

    if (g_instance)
        g_instance->appendEntry(level, category, text);

    if (g_previousHandler)
        g_previousHandler(type, ctx, msg);

    if (type == QtFatalMsg)
        std::abort();
}

QString AppLogger::sanitize(QString text)
{
    static const QRegularExpression bearerRe(QStringLiteral("Bearer\\s+[A-Za-z0-9._\\-]+"),
                                             QRegularExpression::CaseInsensitiveOption);
    static const QRegularExpression tokenJsonRe(
        QStringLiteral("\"(accessToken|refreshToken|password)\"\\s*:\\s*\"[^\"]*\""),
        QRegularExpression::CaseInsensitiveOption);
    text.replace(bearerRe, QStringLiteral("Bearer [oculto]"));
    text.replace(tokenJsonRe, QStringLiteral("\"\\1\":\"[oculto]\""));
    return text;
}

void AppLogger::appendEntry(const QString &level, const QString &category, const QString &message)
{
    const QString cleanMsg = sanitize(message.trimmed());
    if (cleanMsg.isEmpty())
        return;

    const QDateTime now = QDateTime::currentDateTime();
    const QString tsFull = now.toString(QStringLiteral("yyyy-MM-dd HH:mm:ss"));
    const QString tsShort = now.toString(QStringLiteral("HH:mm:ss"));

    const QString line = QStringLiteral("[%1] [%2] [%3] %4\n")
                             .arg(tsFull, level.toUpper(), category, cleanMsg);

    {
        QMutexLocker lock(&m_mutex);
        QFile f(m_logFilePath);
        if (f.open(QIODevice::WriteOnly | QIODevice::Append | QIODevice::Text)) {
            f.write(line.toUtf8());
            f.flush();
        }

        // Mantem logs de debug apenas em disco para nao poluir a janela.
        if (level != QStringLiteral("debug")) {
            m_entries.append(QVariantMap{
                {"time", tsShort},
                {"level", level},
                {"category", category},
                {"message", cleanMsg},
            });
            if (level == QStringLiteral("warn") || level == QStringLiteral("error"))
                ++m_errorCount;
            while (m_entries.size() > kMaxEntries) {
                const QString removedLevel = m_entries.first().toMap().value(QStringLiteral("level")).toString();
                if ((removedLevel == QStringLiteral("warn") || removedLevel == QStringLiteral("error")) && m_errorCount > 0)
                    --m_errorCount;
                m_entries.removeFirst();
            }
        }
    }

    if (level != QStringLiteral("debug")) {
        QMetaObject::invokeMethod(this, &AppLogger::entriesChanged, Qt::QueuedConnection);
    }
}

QVariantList AppLogger::entries() const
{
    QMutexLocker lock(&m_mutex);
    return m_entries;
}

int AppLogger::errorCount() const
{
    QMutexLocker lock(&m_mutex);
    return m_errorCount;
}

void AppLogger::openLogFolder() const
{
    QDir().mkpath(m_logDirPath);
    QDesktopServices::openUrl(QUrl::fromLocalFile(m_logDirPath));
}

void AppLogger::copyAll() const
{
    QStringList lines;
    {
        QMutexLocker lock(&m_mutex);
        lines.reserve(m_entries.size());
        for (const QVariant &v : m_entries) {
            const QVariantMap m = v.toMap();
            lines << QStringLiteral("[%1] [%2] [%3] %4")
                         .arg(m.value("time").toString(),
                              m.value("level").toString().toUpper(),
                              m.value("category").toString(),
                              m.value("message").toString());
        }
    }
    if (QClipboard *cb = QGuiApplication::clipboard())
        cb->setText(lines.join(QLatin1Char('\n')));
}

void AppLogger::clear()
{
    {
        QMutexLocker lock(&m_mutex);
        m_entries.clear();
        m_errorCount = 0;
    }
    emit entriesChanged();
}
