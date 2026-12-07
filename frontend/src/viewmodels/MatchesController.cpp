#include "MatchesController.h"
#include <QDate>

MatchesController::MatchesController(IBackendService *backend, QObject *parent)
    : BaseController(backend, parent)
    , m_season(QString::number(QDate::currentDate().year()))
{
    m_seasonTimer.setSingleShot(true);
    connect(&m_seasonTimer, &QTimer::timeout, this, [this] {
        if (m_collectingSeason && !m_teamId.isEmpty() && !m_syncing)
            triggerSyncBatch(true);
    });

    connect(backend, &IBackendService::responseReady, this,
            [this](IBackendService::Endpoint ep, const QVariantMap &p) {
        using E = IBackendService::Endpoint;
        if (ep == E::MatchList) {
            const int offset = p.value("offset").toInt();
            const QVariantList incoming = p.value("matches").toList();
            if (offset == 0) {
                m_matches.clear();
                m_seenIds.clear();
            }
            for (const QVariant &v : incoming) {
                const QVariantMap item = v.toMap();
                const QString mid = item.value("id").toString();
                if (mid.isEmpty() || m_seenIds.contains(mid))
                    continue;
                m_seenIds.insert(mid);
                m_matches.append(item);
            }
            m_total = p.value("total").toInt();
            m_hasMore = p.value("hasMore").toBool();
            m_loaded = true;
            setLoading(false);
            if (m_loadingMore) {
                m_loadingMore = false;
                emit loadingMoreChanged();
            }
            setError({});
            emit matchesChanged();

            if (m_total == 0 && !m_autoSyncedOnce && !m_syncing && !m_teamId.isEmpty()) {
                m_autoSyncedOnce = true;
                syncNow();
            }
        } else if (ep == E::MatchDetail) {
            m_detail = p;
            m_detailOpen = true;
            const QVariantList parts = p.value("participants").toList();
            int bestIdx = 0;
            for (int i = 0; i < parts.size(); ++i) {
                if (parts.at(i).toMap().value("isTeamMember").toBool()) {
                    bestIdx = i;
                    break;
                }
            }
            m_selectedParticipant = bestIdx;
            setLoading(false);
            setError({});
            emit detailChanged();
            emit selectedParticipantChanged();
        } else if (ep == E::TeamSummary) {
            m_summary = p;
            m_summaryLoaded = true;
            setLoading(false);
            setError({});
            emit summaryChanged();

            if (p.value("totalMatches").toInt() == 0 && !m_autoSyncedOnce && !m_syncing && !m_teamId.isEmpty()) {
                m_autoSyncedOnce = true;
                syncNow();
            }
        } else if (ep == E::SaveTeam || ep == E::SaveAthleteAccounts) {
            if (!m_teamId.isEmpty()) {
                reload();
                reloadSummary();
            }
        } else if (ep == E::SyncHistory) {
            m_syncing = false;
            m_hasMoreSeasonHistory = p.value("hasMoreSeasonHistory").toBool();
            const int totTeam = p.value("totalMatches").toInt();
            const int totSolo = p.value("totalSoloMatches").toInt();
            const int newTeam = p.value("syncedNew").toInt();
            const int newSolo = p.value("syncedSoloNew").toInt();
            const bool rateLim = p.value("rateLimited").toBool();
            const int retrySec = qMax(18, p.value("retryAfterSec").toInt());

            if (!m_teamId.isEmpty()) {
                reload();
                reloadSummary();
            }

            if (m_collectingSeason && m_hasMoreSeasonHistory && !m_teamId.isEmpty()) {
                if (rateLim) {
                    m_syncStatus = QStringLiteral("Cota da Riot API controlada: %1 partidas de equipe + %2 solo já salvas. Retomando em %3s…")
                                       .arg(totTeam).arg(totSolo).arg(retrySec);
                    m_seasonTimer.start(retrySec * 1000);
                } else {
                    m_syncStatus = QStringLiteral("Coletando temporada: %1 partidas de equipe + %2 solo salvas (+%3 novas neste lote)…")
                                       .arg(totTeam).arg(totSolo).arg(newTeam + newSolo);
                    m_seasonTimer.start(3000);
                }
            } else {
                if (m_collectingSeason) {
                    m_collectingSeason = false;
                    m_syncStatus = QStringLiteral("Temporada completa no banco: %1 partidas de equipe e %2 individuais salvas.")
                                       .arg(totTeam).arg(totSolo);
                } else if (rateLim) {
                    m_syncStatus = QStringLiteral("Dados salvos (%1 equipe / %2 solo). Aguarde ~%3s para o próximo lote da Riot API.")
                                       .arg(totTeam).arg(totSolo).arg(retrySec);
                } else if (newTeam + newSolo > 0) {
                    m_syncStatus = QStringLiteral("Sincronizado: +%1 partidas de equipe e +%2 individuais salvas.")
                                       .arg(newTeam).arg(newSolo);
                } else {
                    m_syncStatus.clear();
                }
            }
            emit syncingChanged();
        }
    });

    connect(backend, &IBackendService::requestFailed, this,
            [this](IBackendService::Endpoint ep, const QString &msg) {
        using E = IBackendService::Endpoint;
        if (ep == E::MatchList || ep == E::MatchDetail || ep == E::TeamSummary) {
            setLoading(false);
            if (m_loadingMore) {
                m_loadingMore = false;
                emit loadingMoreChanged();
            }
            setError(msg);
        } else if (ep == E::SyncHistory) {
            m_syncing = false;
            if (m_collectingSeason) {
                // Pausa de seguranca e tenta continuar em caso de limite transitorio 429
                if (msg.contains(QStringLiteral("Limite"), Qt::CaseInsensitive)) {
                    m_syncStatus = QStringLiteral("Aguardando janela de 25s da Riot API para retomar a coleta da temporada…");
                    m_seasonTimer.start(25000);
                } else {
                    m_collectingSeason = false;
                    m_syncStatus.clear();
                    setError(msg);
                }
            } else {
                setError(msg);
            }
            emit syncingChanged();
        }
    });
}

QVariantMap MatchesController::currentParticipant() const
{
    const QVariantList parts = m_detail.value("participants").toList();
    if (m_selectedParticipant >= 0 && m_selectedParticipant < parts.size())
        return parts.at(m_selectedParticipant).toMap();
    return {};
}

void MatchesController::setSeason(const QString &season)
{
    const QString clean = season.trimmed().isEmpty()
                              ? QString::number(QDate::currentDate().year())
                              : season.trimmed();
    if (clean == m_season)
        return;
    stopSeasonCollection();
    m_season = clean;
    m_loaded = false;
    m_summaryLoaded = false;
    emit seasonChanged();
    if (!m_teamId.isEmpty()) {
        reload();
        reloadSummary();
    }
}

void MatchesController::setTeamId(const QString &id)
{
    if (id == m_teamId)
        return;
    m_seasonTimer.stop();
    m_collectingSeason = false;
    m_hasMoreSeasonHistory = false;
    m_syncStatus.clear();
    m_teamId = id;
    m_loaded = false;
    m_summaryLoaded = false;
    m_autoSyncedOnce = false;
    m_loadingMore = false;
    m_syncing = false;
    m_hasMore = false;
    m_total = 0;
    m_matches.clear();
    m_seenIds.clear();
    m_detailOpen = false;
    m_detail.clear();
    m_selectedParticipant = 0;
    m_summary.clear();
    setError({});
    emit matchesChanged();
    emit loadingMoreChanged();
    emit syncingChanged();
    emit detailChanged();
    emit selectedParticipantChanged();
    emit summaryChanged();
}

void MatchesController::ensureSummaryLoaded()
{
    if (!m_summaryLoaded && !m_teamId.isEmpty())
        reloadSummary();
}

void MatchesController::reloadSummary()
{
    if (m_teamId.isEmpty())
        return;
    backend()->fetchTeamSummary(m_teamId, m_season);
}

void MatchesController::ensureLoaded()
{
    if (!m_loaded && !loading() && !m_teamId.isEmpty())
        reload();
}

void MatchesController::reload()
{
    if (m_teamId.isEmpty())
        return;
    setLoading(true);
    setError({});
    backend()->fetchMatches(m_teamId, 0, kPageSize, m_season);
}

void MatchesController::loadMore()
{
    if (m_teamId.isEmpty() || !m_hasMore || m_loadingMore || loading() || m_syncing)
        return;
    m_loadingMore = true;
    emit loadingMoreChanged();
    backend()->fetchMatches(m_teamId, m_matches.size(), kPageSize, m_season);
}

void MatchesController::triggerSyncBatch(bool deep)
{
    if (m_teamId.isEmpty() || m_syncing)
        return;
    m_syncing = true;
    setError({});
    emit syncingChanged();
    const QString targetSeason = (m_season == QStringLiteral("all"))
                                     ? QString::number(QDate::currentDate().year())
                                     : m_season;
    backend()->syncMatchHistory(m_teamId, targetSeason, deep);
}

void MatchesController::syncNow()
{
    triggerSyncBatch(false);
}

void MatchesController::startSeasonCollection()
{
    if (m_teamId.isEmpty())
        return;
    m_collectingSeason = true;
    m_syncStatus = QStringLiteral("Iniciando varredura de partidas da temporada na Riot API…");
    emit syncingChanged();
    if (!m_syncing)
        triggerSyncBatch(true);
}

void MatchesController::stopSeasonCollection()
{
    m_seasonTimer.stop();
    if (!m_collectingSeason)
        return;
    m_collectingSeason = false;
    m_syncStatus = QStringLiteral("Coleta automática pausada. Todas as partidas já baixadas permanecem salvas.");
    emit syncingChanged();
}

void MatchesController::openMatch(const QString &matchId)
{
    if (m_teamId.isEmpty() || matchId.trimmed().isEmpty())
        return;
    setLoading(true);
    setError({});
    backend()->fetchMatchDetail(m_teamId, matchId.trimmed());
}

void MatchesController::closeMatch()
{
    if (!m_detailOpen)
        return;
    m_detailOpen = false;
    m_detail.clear();
    emit detailChanged();
}

void MatchesController::selectParticipant(int index)
{
    const QVariantList parts = m_detail.value("participants").toList();
    if (index < 0 || index >= parts.size() || index == m_selectedParticipant)
        return;
    m_selectedParticipant = index;
    emit selectedParticipantChanged();
}
