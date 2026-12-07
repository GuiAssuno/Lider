// =============================================================================
//  MatchesController — historico paginado (20 por vez) e detalhe de partida
// =============================================================================
#pragma once

#include "BaseController.h"
#include <QSet>
#include <QTimer>
#include <QVariantList>
#include <QVariantMap>

class MatchesController : public BaseController
{
    Q_OBJECT
    Q_PROPERTY(QVariantList matches READ matches NOTIFY matchesChanged)
    Q_PROPERTY(int total READ total NOTIFY matchesChanged)
    Q_PROPERTY(bool hasMore READ hasMore NOTIFY matchesChanged)
    Q_PROPERTY(bool loadingMore READ loadingMore NOTIFY loadingMoreChanged)
    Q_PROPERTY(bool syncing READ syncing NOTIFY syncingChanged)
    Q_PROPERTY(bool collectingSeason READ collectingSeason NOTIFY syncingChanged)
    Q_PROPERTY(bool hasMoreSeasonHistory READ hasMoreSeasonHistory NOTIFY syncingChanged)
    Q_PROPERTY(QString syncStatus READ syncStatus NOTIFY syncingChanged)
    Q_PROPERTY(QString season READ season WRITE setSeason NOTIFY seasonChanged)
    Q_PROPERTY(bool detailOpen READ detailOpen NOTIFY detailChanged)
    Q_PROPERTY(QVariantMap detail READ detail NOTIFY detailChanged)
    Q_PROPERTY(int selectedParticipant READ selectedParticipant NOTIFY selectedParticipantChanged)
    Q_PROPERTY(QVariantMap currentParticipant READ currentParticipant NOTIFY selectedParticipantChanged)
    Q_PROPERTY(QVariantMap summary READ summary NOTIFY summaryChanged)

public:
    explicit MatchesController(IBackendService *backend, QObject *parent = nullptr);

    QVariantList matches() const { return m_matches; }
    int total() const { return m_total; }
    bool hasMore() const { return m_hasMore; }
    bool loadingMore() const { return m_loadingMore; }
    bool syncing() const { return m_syncing; }
    bool collectingSeason() const { return m_collectingSeason; }
    bool hasMoreSeasonHistory() const { return m_hasMoreSeasonHistory; }
    QString syncStatus() const { return m_syncStatus; }
    QString season() const { return m_season; }
    bool detailOpen() const { return m_detailOpen; }
    QVariantMap detail() const { return m_detail; }
    int selectedParticipant() const { return m_selectedParticipant; }
    QVariantMap currentParticipant() const;
    QVariantMap summary() const { return m_summary; }

    void setTeamId(const QString &id);
    void setSeason(const QString &season);

    Q_INVOKABLE void ensureLoaded();
    Q_INVOKABLE void reload();
    Q_INVOKABLE void loadMore();
    Q_INVOKABLE void syncNow();
    Q_INVOKABLE void startSeasonCollection();
    Q_INVOKABLE void stopSeasonCollection();
    Q_INVOKABLE void ensureSummaryLoaded();
    Q_INVOKABLE void reloadSummary();
    Q_INVOKABLE void openMatch(const QString &matchId);
    Q_INVOKABLE void closeMatch();
    Q_INVOKABLE void selectParticipant(int index);

signals:
    void matchesChanged();
    void loadingMoreChanged();
    void syncingChanged();
    void seasonChanged();
    void detailChanged();
    void selectedParticipantChanged();
    void summaryChanged();

private:
    void triggerSyncBatch(bool deep);

    static constexpr int kPageSize = 20;

    QString m_teamId;
    QString m_season;
    bool m_loaded = false;
    bool m_summaryLoaded = false;
    bool m_autoSyncedOnce = false;
    bool m_loadingMore = false;
    bool m_syncing = false;
    bool m_collectingSeason = false;
    bool m_hasMoreSeasonHistory = false;
    QString m_syncStatus;
    QTimer m_seasonTimer;
    bool m_hasMore = false;
    int m_total = 0;
    QVariantList m_matches;
    QSet<QString> m_seenIds;

    bool m_detailOpen = false;
    QVariantMap m_detail;
    int m_selectedParticipant = 0;
    QVariantMap m_summary;
};
