// =============================================================================
//  HttpBackendService — cliente HTTP/HTTPS da API REST LIDER
// =============================================================================
//  • Access token mantido apenas em memoria; refresh token no cofre (TokenStore).
//  • Renovacao automatica em 401 com fila unica (single-flight), respeitando
//    o refresh token de uso unico da API.
//  • Descarta respostas atrasadas de sessoes encerradas (m_sessionEpoch).
//  • Remove tokens do payload antes de emitir responseReady para a UI/QML.
//  • Etapa 4: saveTeam encadeia "salvar time -> enviar logo (multipart)" quando o
//    logo escolhido e um arquivo local. A UI nao precisa saber que sao 2 chamadas.
// =============================================================================
#pragma once

#include "core/IBackendService.h"

#include <QByteArray>
#include <QJsonObject>
#include <QList>
#include <QNetworkAccessManager>

class QNetworkReply;

class HttpBackendService : public IBackendService
{
    Q_OBJECT
public:
    explicit HttpBackendService(const QString &baseUrl, QObject *parent = nullptr);

    void loginWithCredentials(const QString &email, const QString &password) override;
    void registerWithCredentials(const QString &email, const QString &password,
                                 const QString &nick, const QString &tag,
                                 const QString &region) override;
    void restoreSession() override;
    void logoutSession() override;
    void linkRiotAccount(const QString &nick, const QString &tag, const QString &region) override;

    void fetchTeams() override;
    void saveTeam(const QVariantMap &team) override;
    void deleteTeam(const QString &teamId) override;
    void setActiveTeam(const QString &teamId) override;
    void saveAthleteAccounts(const QString &teamId, const QString &playerId,
                             const QVariantMap &payload) override;

    void fetchTeamAnalysis(const QString &teamId, const QString &season = {}) override;
    void fetchPlayerStats(const QString &teamId, const QString &playerId,
                          const QString &season = {}) override;
    void fetchDraftCatalog() override;
    void analyzeDraft(const QString &teamId, const QVariantMap &draft) override;
    void fetchTraining(const QString &teamId, const QString &playerId = {},
                       const QString &season = {}) override;
    void syncAthleteTraining(const QString &teamId, const QString &playerId,
                             const QString &season = {}) override;
    void syncMatchHistory(const QString &teamId, const QString &season = {},
                          bool deep = false) override;
    void fetchMatches(const QString &teamId, int offset = 0, int limit = 20,
                      const QString &season = {}) override;
    void fetchMatchDetail(const QString &teamId, const QString &matchId) override;
    void fetchTeamSummary(const QString &teamId, const QString &season = {}) override;

private:
    struct PendingRequest {
        Endpoint endpoint;
        QByteArray verb;
        QString path;
        QJsonObject body;
        bool hasBody = false;
        bool authenticated = true;
        bool alreadyRetried = false;
        /// Se preenchido, a requisicao e um upload multipart deste arquivo local.
        /// O arquivo e (re)aberto a cada envio, inclusive na repeticao apos renovar o token.
        QString uploadFilePath = {};
        /// Para SaveTeam: arquivo local de logo a enviar assim que o time for salvo.
        QString pendingLogoPath = {};
    };

    void sendRequest(const PendingRequest &req);
    void sendLogoUpload(const QString &teamId, const QString &localPath);
    void startRefresh();
    void handleRefreshFinished(QNetworkReply *reply, quint64 epoch);
    QString extractErrorMessage(QNetworkReply *reply, const QByteArray &rawBody, int statusCode) const;

    QString m_baseUrl;
    QNetworkAccessManager m_net;
    QString m_accessToken;
    quint64 m_sessionEpoch = 0;
    bool m_refreshInFlight = false;
    bool m_restoringSession = false;
    QList<PendingRequest> m_pendingAfterRefresh;
};
