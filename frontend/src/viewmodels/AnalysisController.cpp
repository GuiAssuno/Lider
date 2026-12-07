#include "AnalysisController.h"
#include <QDate>

AnalysisController::AnalysisController(IBackendService *backend, QObject *parent)
    : BaseController(backend, parent)
    , m_season(QString::number(QDate::currentDate().year()))
{
    rebuildSeasonOptions({m_season});

    connect(backend, &IBackendService::responseReady, this,
            [this](IBackendService::Endpoint ep, const QVariantMap &p) {
        if (ep == IBackendService::Endpoint::TeamAnalysis) {
            m_data = p;
            m_loaded = true;
            if (p.contains(QStringLiteral("availableSeasons")))
                rebuildSeasonOptions(p.value(QStringLiteral("availableSeasons")).toList());
            setLoading(false);
            setError({});
            emit dataChanged();
        } else if (ep == IBackendService::Endpoint::PlayerStats) {
            m_player = p;
            m_playerOpen = true;
            setLoading(false);
            setError({});
            emit playerChanged();
        } else if (ep == IBackendService::Endpoint::SyncHistory
                   || ep == IBackendService::Endpoint::SaveTeam
                   || ep == IBackendService::Endpoint::SaveAthleteAccounts) {
            // Sempre que sincronizar partidas ou salvar/editar o time/contas, atualiza estatisticas e nicks!
            if (!m_teamId.isEmpty()) {
                if (ep == IBackendService::Endpoint::SaveAthleteAccounts && m_playerOpen) {
                    const QString updatedPid = p.value(QStringLiteral("playerId")).toString().trimmed();
                    if (!updatedPid.isEmpty())
                        m_openPlayerId = updatedPid;
                }
                reload();
                if (m_playerOpen && !m_openPlayerId.isEmpty())
                    this->backend()->fetchPlayerStats(m_teamId, m_openPlayerId, m_season);
            }
        }
    });
    connect(backend, &IBackendService::requestFailed, this,
            [this](IBackendService::Endpoint ep, const QString &msg) {
        if (ep == IBackendService::Endpoint::TeamAnalysis || ep == IBackendService::Endpoint::PlayerStats) {
            setLoading(false);
            setError(msg);
        }
    });
}

void AnalysisController::rebuildSeasonOptions(const QVariantList &rawSeasons)
{
    QStringList keys;
    for (const QVariant &v : rawSeasons) {
        const QString s = v.toString().trimmed();
        if (!s.isEmpty() && s != QStringLiteral("all") && !keys.contains(s))
            keys.append(s);
    }
    const QString curYear = QString::number(QDate::currentDate().year());
    if (!keys.contains(curYear))
        keys.prepend(curYear);

    QStringList opts;
    for (const QString &k : keys)
        opts.append(QStringLiteral("Temporada ") + k);
    keys.append(QStringLiteral("all"));
    opts.append(QStringLiteral("Todas as temporadas"));

    if (keys != m_seasonKeys || opts != m_seasonOptions) {
        m_seasonKeys = keys;
        m_seasonOptions = opts;
        emit seasonChanged();
    }
}

int AnalysisController::seasonIndex() const
{
    const int idx = m_seasonKeys.indexOf(m_season);
    return idx >= 0 ? idx : 0;
}

void AnalysisController::selectSeasonIndex(int index)
{
    if (index < 0 || index >= m_seasonKeys.size())
        return;
    setSeason(m_seasonKeys.at(index));
}

void AnalysisController::setSeason(const QString &season)
{
    const QString clean = season.trimmed().isEmpty()
                              ? QString::number(QDate::currentDate().year())
                              : season.trimmed();
    if (clean == m_season)
        return;
    m_season = clean;
    m_loaded = false;
    emit seasonChanged();
    if (!m_teamId.isEmpty()) {
        reload();
        if (m_playerOpen && !m_openPlayerId.isEmpty())
            backend()->fetchPlayerStats(m_teamId, m_openPlayerId, m_season);
    }
}

void AnalysisController::setTeamId(const QString &id)
{
    if (id == m_teamId) return;
    m_teamId = id;
    m_loaded = false;
    m_data.clear();
    m_playerOpen = false;
    m_openPlayerId.clear();
    m_player.clear();
    emit dataChanged();
    emit playerChanged();
}

void AnalysisController::ensureLoaded() { if (!m_loaded && !loading()) reload(); }

void AnalysisController::reload()
{
    if (m_teamId.isEmpty()) return;
    setLoading(true);
    setError({});
    backend()->fetchTeamAnalysis(m_teamId, m_season);
}

void AnalysisController::openPlayer(const QString &playerId)
{
    if (m_teamId.isEmpty() || playerId.trimmed().isEmpty())
        return;
    m_openPlayerId = playerId.trimmed();
    setLoading(true);
    setError({});
    backend()->fetchPlayerStats(m_teamId, m_openPlayerId, m_season);
}

void AnalysisController::closePlayer()
{
    m_playerOpen = false;
    m_openPlayerId.clear();
    m_player.clear();
    emit playerChanged();
}
