// =============================================================================
//  RoutedBackendService — roteia cada Endpoint entre API real e Mock
// =============================================================================
//  Permite migrar o launcher etapa a etapa sem mexer em controllers ou telas.
//  Na Etapa 3, autenticacao, perfil e times vao para HttpBackendService;
//  analise, draft, treino e sync continuam no MockBackendService.
// =============================================================================
#pragma once

#include "core/IBackendService.h"

#include <QSet>

class RoutedBackendService : public IBackendService
{
    Q_OBJECT
public:
    RoutedBackendService(IBackendService *realService,
                         IBackendService *mockService,
                         QObject *parent = nullptr);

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
    IBackendService *targetFor(Endpoint ep) const;

    IBackendService *m_real;
    IBackendService *m_mock;
    QSet<Endpoint> m_realEndpoints;
};
