#include "MatchesController.h"

MatchesController::MatchesController(IBackendService *backend, QObject *parent)
    : BaseController(backend, parent)
{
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

            // Se for a primeira abertura de um time recem-criado sem partidas no banco,
            // dispara uma sincronizacao inicial automatica.
            if (m_total == 0 && !m_autoSyncedOnce && !m_syncing && !m_teamId.isEmpty()) {
                m_autoSyncedOnce = true;
                syncNow();
            }
        } else if (ep == E::MatchDetail) {
            m_detail = p;
            m_detailOpen = true;
            // Seleciona por padrao o primeiro membro do nosso time na partida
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
        } else if (ep == E::SyncHistory) {
            if (m_syncing) {
                m_syncing = false;
                emit syncingChanged();
            }
            if (!m_teamId.isEmpty()) {
                reload();
                reloadSummary();
            }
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
            if (m_syncing) {
                m_syncing = false;
                emit syncingChanged();
            }
            setError(msg);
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

void MatchesController::setTeamId(const QString &id)
{
    if (id == m_teamId)
        return;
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
    backend()->fetchTeamSummary(m_teamId);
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
    backend()->fetchMatches(m_teamId, 0, kPageSize);
}

void MatchesController::loadMore()
{
    if (m_teamId.isEmpty() || !m_hasMore || m_loadingMore || loading() || m_syncing)
        return;
    m_loadingMore = true;
    emit loadingMoreChanged();
    backend()->fetchMatches(m_teamId, m_matches.size(), kPageSize);
}

void MatchesController::syncNow()
{
    if (m_teamId.isEmpty() || m_syncing)
        return;
    m_syncing = true;
    setError({});
    emit syncingChanged();
    backend()->syncMatchHistory(m_teamId);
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
