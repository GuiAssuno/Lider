// =============================================================================
//  IBackendService — CONTRATO entre o frontend e o backend (API em nuvem)
// =============================================================================
//  Implementacoes concretas em src/services/:
//    • MockBackendService   — dados simulados locais (resources/mock/*.json)
//    • HttpBackendService   — API REST real (QNetworkAccessManager + JWT)
//    • RoutedBackendService — roteia cada Endpoint entre real e mock
//
//  Decisoes de design:
//    • Tudo e ASSINCRONO (nenhum metodo bloqueia a thread da UI).
//    • Os payloads sao QVariantMap (JSON): o QML consome direto, e novos campos
//      nao quebram o frontend (escalabilidade/compatibilidade evolutiva).
//    • Uma unica dupla de sinais (`responseReady`/`requestFailed`) evita explosao
//      de sinais a cada endpoint novo, mais `sessionExpired` para expiracao global.
// =============================================================================
#pragma once

#include <QObject>
#include <QString>
#include <QVariantList>
#include <QVariantMap>

class IBackendService : public QObject
{
    Q_OBJECT
public:
    /// Identifica a qual chamada uma resposta pertence.
    enum class Endpoint {
        Login,         ///< payload: { profile:{nick,tag,region,level,iconUrl,email}, needsLink:bool }
        Register,      ///< payload: { profile:{...}, needsLink:bool }
        Logout,        ///< payload: {}
        Me,            ///< payload: { profile:{...}, needsLink:bool, activeTeamId }
        LinkAccount,   ///< payload: { profile:{...}, needsLink:bool }
        Teams,         ///< payload: { teams:[...], activeTeamId }
        SaveTeam,      ///< payload: { team:{...} }
        DeleteTeam,    ///< payload: { teamId }
        ActiveTeam,    ///< payload: { activeTeamId }
        TeamAnalysis,  ///< payload: ver resources/mock/analysis.json
        PlayerStats,   ///< payload: ver resources/mock/players.json (um jogador)
        DraftCatalog,  ///< payload: ver resources/mock/draft.json
        DraftAnalysis, ///< payload: { seq, allyType, confidence, suggestions[], ... }
        Training,      ///< payload: ver resources/mock/training.json
        SyncHistory,   ///< payload: { teamId, syncedNew, totalMatches }
        UploadLogo,    ///< payload: { teamId, logoPath }  (URL publica do logo recodificado)
        MatchList,           ///< payload: { matches:[...], total, offset, limit, hasMore }
        MatchDetail,         ///< payload: detalhe completo da partida (10 jogadores, itens, ouro, danos, skills)
        TeamSummary,         ///< payload: { totalMatches, wins, winRate, updatedAt, groups[], recentMatches[] }
        SaveAthleteAccounts, ///< payload: { team:{...}, playerId }
        SyncAthleteTraining  ///< payload: relatório completo de treino após sincronizar contas do atleta
    };
    Q_ENUM(Endpoint)

    explicit IBackendService(QObject *parent = nullptr) : QObject(parent) {}
    ~IBackendService() override = default;

    // ---- Autenticacao, sessao e perfil (RF-L01..L04) ------------------------
    // Login apenas por e-mail e senha. O cadastro exige a conta Riot (Nick#Tag),
    // e o servidor vincula o PUUID a conta no momento da criacao.
    virtual void loginWithCredentials(const QString &email, const QString &password) = 0;
    virtual void registerWithCredentials(const QString &email, const QString &password,
                                         const QString &nick, const QString &tag,
                                         const QString &region) = 0;
    virtual void restoreSession() = 0;
    virtual void logoutSession() = 0;
    virtual void linkRiotAccount(const QString &nick, const QString &tag, const QString &region) = 0;

    // ---- Times (RF-L07..L10) ------------------------------------------------
    /// id vazio => criacao. Se `logoPath` for um arquivo local (file://), a implementacao
    /// envia o logo logo apos salvar (UploadLogo). URLs http(s) significam "logo inalterado".
    virtual void saveTeam(const QVariantMap &team) = 0;
    virtual void fetchTeams() = 0;
    virtual void deleteTeam(const QString &teamId) = 0;
    virtual void setActiveTeam(const QString &teamId) = 0;
    virtual void saveAthleteAccounts(const QString &teamId, const QString &playerId,
                                     const QVariantMap &payload) = 0;

    // ---- Analise do time (RF-A01..A08) --------------------------------------
    virtual void fetchTeamAnalysis(const QString &teamId, const QString &season = {}) = 0;
    virtual void fetchPlayerStats(const QString &teamId, const QString &playerId,
                                  const QString &season = {}) = 0;

    // ---- Draft (RF-D01..D09) ------------------------------------------------
    virtual void fetchDraftCatalog() = 0;
    /// `draft` = { seq, ally:{bans[],picks[]}, enemy:{bans[],picks[]} }.
    /// O backend DEVE devolver o mesmo `seq` para descartar respostas atrasadas.
    virtual void analyzeDraft(const QString &teamId, const QVariantMap &draft) = 0;

    // ---- Treino (RF-T01..T03) -----------------------------------------------
    virtual void fetchTraining(const QString &teamId, const QString &playerId = {},
                               const QString &season = {}) = 0;
    virtual void syncAthleteTraining(const QString &teamId, const QString &playerId,
                                     const QString &season = {}) = 0;

    // ---- Historico e sincronizacao de partidas (RF-L12 / RF-A05) ------------
    virtual void syncMatchHistory(const QString &teamId, const QString &season = {},
                                  bool deep = false) = 0;
    virtual void fetchMatches(const QString &teamId, int offset = 0, int limit = 20,
                              const QString &season = {}) = 0;
    virtual void fetchMatchDetail(const QString &teamId, const QString &matchId) = 0;
    virtual void fetchTeamSummary(const QString &teamId, const QString &season = {}) = 0;

signals:
    void responseReady(IBackendService::Endpoint endpoint, const QVariantMap &payload);
    void requestFailed(IBackendService::Endpoint endpoint, const QString &message);
    void sessionExpired(const QString &message);
};
