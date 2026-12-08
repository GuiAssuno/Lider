#include "HttpBackendService.h"
#include "TokenStore.h"

#include <QDebug>
#include <QFile>
#include <QFileInfo>
#include <QHttpMultiPart>
#include <QHttpPart>
#include <QJsonDocument>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QUrl>

namespace {
constexpr int kDefaultTimeoutMs = 15000;
constexpr int kUploadTimeoutMs = 90000;   // upload de arquivo ou lote de sincronização da temporada

QString normalizeBaseUrl(QString url)
{
    url = url.trimmed();
    while (url.endsWith('/'))
        url.chop(1);
    return url;
}

QString encodedPathSegment(const QString &value)
{
    return QString::fromUtf8(QUrl::toPercentEncoding(value.trimmed()));
}

/// Converte o logoPath vindo da UI em caminho local, se for um arquivo novo a enviar.
/// URLs http(s) (logo já no servidor) ou vazio => não há nada para subir.
QString localLogoPath(const QString &logoPath)
{
    if (logoPath.isEmpty())
        return {};
    const QUrl url(logoPath);
    if (url.isLocalFile())
        return url.toLocalFile();
    if (url.scheme().isEmpty() && QFileInfo::exists(logoPath))
        return logoPath;   // caminho local sem esquema
    return {};
}

QByteArray mimeForSuffix(const QString &suffix)
{
    const QString s = suffix.toLower();
    if (s == "png") return "image/png";
    if (s == "webp") return "image/webp";
    return "image/jpeg";   // o servidor ignora este valor e detecta pelo conteúdo
}
}

HttpBackendService::HttpBackendService(const QString &baseUrl, QObject *parent)
    : IBackendService(parent)
    , m_baseUrl(normalizeBaseUrl(baseUrl))
{
}

// ------------------------------------------------------------ Autenticacao ---
void HttpBackendService::loginWithCredentials(const QString &email, const QString &password)
{
    sendRequest({Endpoint::Login, "POST", QStringLiteral("/auth/login"),
                 QJsonObject{{"email", email}, {"password", password}}, true, false, false});
}

void HttpBackendService::registerWithCredentials(const QString &email, const QString &password,
                                                 const QString &nick, const QString &tag,
                                                 const QString &region)
{
    sendRequest({Endpoint::Register, "POST", QStringLiteral("/auth/register"),
                 QJsonObject{{"email", email}, {"password", password},
                             {"nick", nick}, {"tag", tag}, {"region", region}},
                 true, false, false});
}

void HttpBackendService::restoreSession()
{
    const QString storedRefresh = TokenStore::loadRefreshToken();
    if (storedRefresh.isEmpty()) {
        emit requestFailed(Endpoint::Me, QString());
        return;
    }

    m_restoringSession = true;
    m_pendingAfterRefresh.append({Endpoint::Me, "GET", QStringLiteral("/me"), {}, false, true, true});
    startRefresh();
}

void HttpBackendService::logoutSession()
{
    // Invalida qualquer resposta atrasada da sessao anterior.
    ++m_sessionEpoch;
    m_refreshInFlight = false;
    m_restoringSession = false;
    m_pendingAfterRefresh.clear();

    const QString refreshToken = TokenStore::loadRefreshToken();
    m_accessToken.clear();
    TokenStore::clearRefreshToken();

    if (!refreshToken.isEmpty()) {
        QNetworkRequest req(QUrl(m_baseUrl + QStringLiteral("/auth/logout")));
        req.setTransferTimeout(kDefaultTimeoutMs);
        req.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
        const QByteArray payload = QJsonDocument(QJsonObject{{"refreshToken", refreshToken}})
                                       .toJson(QJsonDocument::Compact);
        QNetworkReply *reply = m_net.post(req, payload);
        connect(reply, &QNetworkReply::finished, reply, &QObject::deleteLater);
    }

    emit responseReady(Endpoint::Logout, {});
}

void HttpBackendService::linkRiotAccount(const QString &nick, const QString &tag,
                                         const QString &region)
{
    sendRequest({Endpoint::LinkAccount, "PUT", QStringLiteral("/me/riot-account"),
                 QJsonObject{{"nick", nick}, {"tag", tag}, {"region", region}}, true, true, false});
}

// ------------------------------------------------------------------ Times ----
void HttpBackendService::fetchTeams()
{
    sendRequest({Endpoint::Teams, "GET", QStringLiteral("/teams"), {}, false, true, false});
}

void HttpBackendService::saveTeam(const QVariantMap &team)
{
    const QString teamId = team.value(QStringLiteral("id")).toString().trimmed();
    const bool isNew = teamId.isEmpty();

    QJsonObject body = QJsonObject::fromVariantMap(team);
    body.remove(QStringLiteral("id"));
    // Não envia o caminho local do arquivo ao servidor (ele ignoraria e vaza o caminho do disco).
    body.remove(QStringLiteral("logoPath"));

    PendingRequest req{Endpoint::SaveTeam,
                       isNew ? QByteArray("POST") : QByteArray("PUT"),
                       isNew ? QStringLiteral("/teams") : (QStringLiteral("/teams/") + encodedPathSegment(teamId)),
                       body, true, true, false};
    req.pendingLogoPath = localLogoPath(team.value(QStringLiteral("logoPath")).toString());
    sendRequest(req);
}

void HttpBackendService::sendLogoUpload(const QString &teamId, const QString &localPath)
{
    PendingRequest req{Endpoint::UploadLogo, "POST",
                       QStringLiteral("/teams/") + encodedPathSegment(teamId) + QStringLiteral("/logo"),
                       {}, false, true, false};
    req.uploadFilePath = localPath;
    sendRequest(req);
}

void HttpBackendService::deleteTeam(const QString &teamId)
{
    sendRequest({Endpoint::DeleteTeam, "DELETE", QStringLiteral("/teams/") + encodedPathSegment(teamId),
                 {}, false, true, false});
}

void HttpBackendService::setActiveTeam(const QString &teamId)
{
    sendRequest({Endpoint::ActiveTeam, "PUT", QStringLiteral("/me/active-team"),
                 QJsonObject{{"teamId", teamId}}, true, true, false});
}

void HttpBackendService::saveAthleteAccounts(const QString &teamId, const QString &playerId,
                                             const QVariantMap &payload)
{
    const QString path = QStringLiteral("/teams/%1/players/%2/accounts")
                             .arg(encodedPathSegment(teamId), encodedPathSegment(playerId));
    sendRequest({Endpoint::SaveAthleteAccounts, "PUT", path,
                 QJsonObject::fromVariantMap(payload), true, true, false});
}

// ----------------------------------------- Analise e Estatisticas Reais ------
void HttpBackendService::fetchTeamAnalysis(const QString &teamId, const QString &season)
{
    QString path = QStringLiteral("/teams/%1/analysis").arg(encodedPathSegment(teamId));
    if (!season.trimmed().isEmpty())
        path += QStringLiteral("?season=") + encodedPathSegment(season);
    sendRequest({Endpoint::TeamAnalysis, "GET", path, {}, false, true, false});
}

void HttpBackendService::fetchPlayerStats(const QString &teamId, const QString &playerId,
                                          const QString &season)
{
    QString path = QStringLiteral("/teams/%1/players/%2/stats")
                       .arg(encodedPathSegment(teamId), encodedPathSegment(playerId));
    if (!season.trimmed().isEmpty())
        path += QStringLiteral("?season=") + encodedPathSegment(season);
    sendRequest({Endpoint::PlayerStats, "GET", path, {}, false, true, false});
}

void HttpBackendService::fetchDraftCatalog()
{
    sendRequest({Endpoint::DraftCatalog, "GET", QStringLiteral("/draft/catalog"), {}, false, true, false});
}

void HttpBackendService::analyzeDraft(const QString &teamId, const QVariantMap &draft)
{
    const QString tid = teamId.trimmed().isEmpty() ? QStringLiteral("0") : encodedPathSegment(teamId);
    const QString path = QStringLiteral("/teams/%1/draft/analyze").arg(tid);
    sendRequest({Endpoint::DraftAnalysis, "POST", path,
                 QJsonObject::fromVariantMap(draft), true, true, false});
}

void HttpBackendService::fetchTraining(const QString &teamId, const QString &playerId,
                                       const QString &season)
{
    QString path = QStringLiteral("/teams/%1/training").arg(encodedPathSegment(teamId));
    QStringList qs;
    if (!playerId.trimmed().isEmpty())
        qs.append(QStringLiteral("player_id=") + encodedPathSegment(playerId));
    if (!season.trimmed().isEmpty())
        qs.append(QStringLiteral("season=") + encodedPathSegment(season));
    if (!qs.isEmpty())
        path += QLatin1Char('?') + qs.join(QLatin1Char('&'));
    sendRequest({Endpoint::Training, "GET", path, {}, false, true, false});
}

void HttpBackendService::syncAthleteTraining(const QString &teamId, const QString &playerId,
                                             const QString &season)
{
    QString path = QStringLiteral("/teams/%1/training/athletes/%2/sync")
                       .arg(encodedPathSegment(teamId), encodedPathSegment(playerId));
    if (!season.trimmed().isEmpty())
        path += QStringLiteral("?season=") + encodedPathSegment(season);
    sendRequest({Endpoint::SyncAthleteTraining, "POST", path, {}, false, true, false});
}

void HttpBackendService::syncMatchHistory(const QString &teamId, const QString &season, bool deep)
{
    QString path = QStringLiteral("/teams/%1/sync?deep=%2")
                       .arg(encodedPathSegment(teamId), deep ? QStringLiteral("true") : QStringLiteral("false"));
    if (!season.trimmed().isEmpty())
        path += QStringLiteral("&season=") + encodedPathSegment(season);
    sendRequest({Endpoint::SyncHistory, "POST", path, {}, false, true, false});
}

void HttpBackendService::fetchMatches(const QString &teamId, int offset, int limit, const QString &season)
{
    QString path = QStringLiteral("/teams/%1/matches?limit=%2&offset=%3")
                       .arg(encodedPathSegment(teamId))
                       .arg(qBound(1, limit, 20))
                       .arg(qMax(0, offset));
    if (!season.trimmed().isEmpty())
        path += QStringLiteral("&season=") + encodedPathSegment(season);
    sendRequest({Endpoint::MatchList, "GET", path, {}, false, true, false});
}

void HttpBackendService::fetchMatchDetail(const QString &teamId, const QString &matchId)
{
    const QString path = QStringLiteral("/teams/%1/matches/%2")
                             .arg(encodedPathSegment(teamId), encodedPathSegment(matchId));
    sendRequest({Endpoint::MatchDetail, "GET", path, {}, false, true, false});
}

void HttpBackendService::fetchTeamSummary(const QString &teamId, const QString &season)
{
    QString path = QStringLiteral("/teams/%1/summary").arg(encodedPathSegment(teamId));
    if (!season.trimmed().isEmpty())
        path += QStringLiteral("?season=") + encodedPathSegment(season);
    sendRequest({Endpoint::TeamSummary, "GET", path, {}, false, true, false});
}

// ----------------------------------------------------- Nucleo HTTP & Refresh -
void HttpBackendService::sendRequest(const PendingRequest &req)
{
    // Se uma renovacao de token ja esta rodando, enfileira chamadas autenticadas
    // para evitar disparar multiplos 401 em paralelo.
    if (req.authenticated && m_refreshInFlight) {
        m_pendingAfterRefresh.append(req);
        return;
    }

    const bool isUpload = !req.uploadFilePath.isEmpty();
    const bool slowEndpoint = isUpload
                              || req.endpoint == Endpoint::SyncHistory
                              || req.endpoint == Endpoint::SyncAthleteTraining;

    QNetworkRequest netReq(QUrl(m_baseUrl + req.path));
    netReq.setTransferTimeout(slowEndpoint ? kUploadTimeoutMs : kDefaultTimeoutMs);
    netReq.setRawHeader("Accept", "application/json");
    if (req.authenticated && !m_accessToken.isEmpty())
        netReq.setRawHeader("Authorization", "Bearer " + m_accessToken.toUtf8());

    QNetworkReply *reply = nullptr;
    if (isUpload) {
        // Reabre o arquivo a cada tentativa: o fluxo anterior já foi consumido.
        auto *multipart = new QHttpMultiPart(QHttpMultiPart::FormDataType);
        auto *file = new QFile(req.uploadFilePath, multipart);   // vive enquanto o multipart viver
        if (!file->open(QIODevice::ReadOnly)) {
            delete multipart;
            emit requestFailed(req.endpoint, tr("Não foi possível ler o arquivo do logo."));
            return;
        }
        const QString suffix = QFileInfo(req.uploadFilePath).suffix();
        QHttpPart part;
        part.setHeader(QNetworkRequest::ContentTypeHeader, mimeForSuffix(suffix));
        part.setHeader(QNetworkRequest::ContentDispositionHeader,
                       QStringLiteral("form-data; name=\"file\"; filename=\"logo.%1\"").arg(suffix.toLower()));
        part.setBodyDevice(file);
        multipart->append(part);

        reply = m_net.post(netReq, multipart);
        multipart->setParent(reply);   // arquivo e multipart são liberados junto com a resposta
    } else {
        QByteArray payload;
        if (req.hasBody) {
            netReq.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
            payload = QJsonDocument(req.body).toJson(QJsonDocument::Compact);
        } else if (req.verb == "POST" || req.verb == "PUT" || req.verb == "PATCH") {
            netReq.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
            payload = QByteArrayLiteral("{}");
        }
        reply = m_net.sendCustomRequest(netReq, req.verb, payload);
    }

    const quint64 epoch = m_sessionEpoch;
    connect(reply, &QNetworkReply::finished, this, [this, reply, req, epoch] {
        reply->deleteLater();
        if (epoch != m_sessionEpoch)
            return;

        const int statusCode = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
        const QByteArray rawBody = reply->readAll();

        // 401 em rota autenticada -> tenta renovar o token uma unica vez.
        if (statusCode == 401 && req.authenticated && !req.alreadyRetried) {
            PendingRequest retry = req;
            retry.alreadyRetried = true;
            m_pendingAfterRefresh.append(retry);
            startRefresh();
            return;
        }

        if (statusCode == 204) {
            emit responseReady(req.endpoint, {});
            return;
        }

        if (reply->error() != QNetworkReply::NoError || statusCode < 200 || statusCode >= 300) {
            if (req.endpoint == Endpoint::Me && m_restoringSession) {
                m_restoringSession = false;
                if (statusCode == 401) {
                    m_accessToken.clear();
                    TokenStore::clearRefreshToken();
                    emit requestFailed(Endpoint::Me, QString());
                    return;
                }
            }
            const QString errMsg = extractErrorMessage(reply, rawBody, statusCode);
            qWarning().noquote() << QStringLiteral("[HTTP] %1 %2 -> status %3: %4")
                                        .arg(QString::fromLatin1(req.verb), req.path)
                                        .arg(statusCode)
                                        .arg(errMsg);
            emit requestFailed(req.endpoint, errMsg);
            return;
        }

        QJsonObject obj;
        if (!rawBody.isEmpty()) {
            const QJsonDocument doc = QJsonDocument::fromJson(rawBody);
            if (doc.isObject())
                obj = doc.object();
        }

        if (req.endpoint == Endpoint::Login || req.endpoint == Endpoint::Register) {
            const QString access = obj.value(QStringLiteral("accessToken")).toString();
            const QString refresh = obj.value(QStringLiteral("refreshToken")).toString();
            if (!access.isEmpty())
                m_accessToken = access;
            if (!refresh.isEmpty())
                TokenStore::saveRefreshToken(refresh);

            // Nunca repassa tokens para controllers/QML.
            obj.remove(QStringLiteral("accessToken"));
            obj.remove(QStringLiteral("refreshToken"));
            obj.remove(QStringLiteral("tokenType"));
            obj.remove(QStringLiteral("expiresIn"));
        }

        if (req.endpoint == Endpoint::Me)
            m_restoringSession = false;

        emit responseReady(req.endpoint, obj.toVariantMap());

        // Etapa 4: time salvo -> agora sim existe `id` para enviar o logo pendente.
        if (req.endpoint == Endpoint::SaveTeam && !req.pendingLogoPath.isEmpty()) {
            const QString savedId = obj.value(QStringLiteral("team")).toObject()
                                        .value(QStringLiteral("id")).toString();
            if (!savedId.isEmpty())
                sendLogoUpload(savedId, req.pendingLogoPath);
        }
    });
}

void HttpBackendService::startRefresh()
{
    if (m_refreshInFlight)
        return;

    const QString refreshToken = TokenStore::loadRefreshToken();
    if (refreshToken.isEmpty()) {
        const bool wasRestoring = m_restoringSession;
        m_restoringSession = false;
        m_accessToken.clear();
        m_pendingAfterRefresh.clear();
        if (wasRestoring)
            emit requestFailed(Endpoint::Me, QString());
        else
            emit sessionExpired(tr("Sessão expirada. Faça login novamente."));
        return;
    }

    m_refreshInFlight = true;
    const quint64 epoch = m_sessionEpoch;

    QNetworkRequest req(QUrl(m_baseUrl + QStringLiteral("/auth/refresh")));
    req.setTransferTimeout(kDefaultTimeoutMs);
    req.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
    req.setRawHeader("Accept", "application/json");
    const QByteArray payload = QJsonDocument(QJsonObject{{"refreshToken", refreshToken}})
                                   .toJson(QJsonDocument::Compact);

    QNetworkReply *reply = m_net.post(req, payload);
    connect(reply, &QNetworkReply::finished, this, [this, reply, epoch] {
        handleRefreshFinished(reply, epoch);
    });
}

void HttpBackendService::handleRefreshFinished(QNetworkReply *reply, quint64 epoch)
{
    reply->deleteLater();
    if (epoch != m_sessionEpoch)
        return;

    m_refreshInFlight = false;
    const int statusCode = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    const QByteArray rawBody = reply->readAll();

    const QList<PendingRequest> queued = m_pendingAfterRefresh;
    m_pendingAfterRefresh.clear();

    if (reply->error() == QNetworkReply::NoError && statusCode >= 200 && statusCode < 300) {
        const QJsonObject obj = QJsonDocument::fromJson(rawBody).object();
        const QString newAccess = obj.value(QStringLiteral("accessToken")).toString();
        const QString newRefresh = obj.value(QStringLiteral("refreshToken")).toString();
        if (!newAccess.isEmpty() && !newRefresh.isEmpty()) {
            m_accessToken = newAccess;
            TokenStore::saveRefreshToken(newRefresh);
            for (const PendingRequest &pending : queued)
                sendRequest(pending);
            return;
        }
    }

    const bool wasRestoring = m_restoringSession;
    m_restoringSession = false;

    // 401/403 indica token invalido, expirado ou reutilizado -> encerra sessao.
    if (statusCode == 401 || statusCode == 403) {
        ++m_sessionEpoch;
        m_accessToken.clear();
        TokenStore::clearRefreshToken();
        if (wasRestoring)
            emit requestFailed(Endpoint::Me, QString());
        else
            emit sessionExpired(extractErrorMessage(reply, rawBody, statusCode));
        return;
    }

    // Queda de rede / timeout: preserva o refresh token no cofre e reporta erro.
    const QString errMsg = extractErrorMessage(reply, rawBody, statusCode);
    for (const PendingRequest &pending : queued)
        emit requestFailed(pending.endpoint, wasRestoring ? QString() : errMsg);
}

QString HttpBackendService::extractErrorMessage(QNetworkReply *reply, const QByteArray &rawBody,
                                                int statusCode) const
{
    if (!rawBody.isEmpty()) {
        const QJsonDocument doc = QJsonDocument::fromJson(rawBody);
        if (doc.isObject()) {
            const QString msg = doc.object().value(QStringLiteral("message")).toString().trimmed();
            if (!msg.isEmpty())
                return msg;
        }
    }

    if (reply->error() == QNetworkReply::TimeoutError ||
        reply->error() == QNetworkReply::OperationCanceledError) {
        return tr("Tempo limite excedido ao conectar ao servidor.");
    }

    if (statusCode == 0)
        return tr("Sem conexão com o servidor.");
    if (statusCode == 401)
        return tr("Sessão expirada. Faça login novamente.");
    if (statusCode == 413)
        return tr("A imagem excede o limite de 2 MB.");
    if (statusCode >= 500)
        return tr("Erro interno no servidor. Tente novamente.");

    return tr("Não foi possível concluir a requisição.");
}
