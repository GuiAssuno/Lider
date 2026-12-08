#include "TrainingController.h"
#include <QDate>

TrainingController::TrainingController(IBackendService *backend, QObject *parent)
    : BaseController(backend, parent)
    , m_season(QString::number(QDate::currentDate().year()))
{
    connect(backend, &IBackendService::responseReady, this,
            [this](IBackendService::Endpoint ep, const QVariantMap &p) {
        using E = IBackendService::Endpoint;
        if (ep == E::Training || ep == E::SyncAthleteTraining) {
            m_data = p;
            m_loaded = true;
            setLoading(false);
            setError({});

            const QString srvPid = p.value(QStringLiteral("selectedPlayerId")).toString().trimmed();
            if (!srvPid.isEmpty() && srvPid != m_selectedPlayerId) {
                m_selectedPlayerId = srvPid;
                emit selectedPlayerIdChanged();
            }

            if (ep == E::SyncAthleteTraining) {
                m_syncing = false;
                const QVariantMap sr = p.value(QStringLiteral("syncResult")).toMap();
                const int newT = sr.value(QStringLiteral("syncedNew")).toInt();
                const int newS = sr.value(QStringLiteral("syncedSoloNew")).toInt();
                if (sr.value(QStringLiteral("rateLimited")).toBool()) {
                    m_syncStatus = QStringLiteral("Limite da Riot API atingido; análise atualizada com os jogos já salvos.");
                } else if (newT + newS > 0) {
                    m_syncStatus = QStringLiteral("Histórico atualizado: +%1 partidas de equipe e +%2 solo analisadas.")
                                       .arg(newT).arg(newS);
                } else {
                    m_syncStatus = QStringLiteral("Histórico do atleta já está atualizado para esta temporada.");
                }
                emit syncingChanged();
            }
            emit dataChanged();
        } else if (ep == E::SaveTeam || ep == E::SaveAthleteAccounts || ep == E::SyncHistory) {
            if (!m_teamId.isEmpty() && m_loaded)
                reload();
        }
    });
    connect(backend, &IBackendService::requestFailed, this,
            [this](IBackendService::Endpoint ep, const QString &msg) {
        using E = IBackendService::Endpoint;
        if (ep == E::Training) {
            setLoading(false);
            setError(msg);
        } else if (ep == E::SyncAthleteTraining) {
            m_syncing = false;
            m_syncStatus.clear();
            setLoading(false);
            setError(msg);
            emit syncingChanged();
        }
    });
}

void TrainingController::setTeamId(const QString &id)
{
    if (id == m_teamId) return;
    m_teamId = id;
    m_selectedPlayerId.clear();
    m_loaded = false;
    m_syncing = false;
    m_syncStatus.clear();
    m_data.clear();
    emit selectedPlayerIdChanged();
    emit syncingChanged();
    emit dataChanged();
}

void TrainingController::setSeason(const QString &season)
{
    const QString clean = season.trimmed().isEmpty()
                              ? QString::number(QDate::currentDate().year())
                              : season.trimmed();
    if (clean == m_season) return;
    m_season = clean;
    m_loaded = false;
    emit seasonChanged();
    if (!m_teamId.isEmpty())
        reload();
}

void TrainingController::ensureLoaded() { if (!m_loaded && !loading()) reload(); }

void TrainingController::reload()
{
    if (m_teamId.isEmpty()) return;
    setLoading(true);
    setError({});
    backend()->fetchTraining(m_teamId, m_selectedPlayerId, m_season);
}

void TrainingController::selectPlayer(const QString &playerId)
{
    const QString clean = playerId.trimmed();
    if (clean.isEmpty() || (clean == m_selectedPlayerId && m_loaded))
        return;
    m_selectedPlayerId = clean;
    m_syncStatus.clear();
    emit selectedPlayerIdChanged();
    emit syncingChanged();
    reload();
}

void TrainingController::syncSelectedPlayer()
{
    if (m_teamId.isEmpty() || m_selectedPlayerId.isEmpty() || m_syncing)
        return;
    m_syncing = true;
    m_syncStatus = QStringLiteral("Buscando partidas Solo e em Equipe de todas as contas deste atleta…");
    setLoading(true);
    setError({});
    emit syncingChanged();
    backend()->syncAthleteTraining(m_teamId, m_selectedPlayerId, m_season);
}

void TrainingController::toggleGoal(const QString &goalId)
{
    QVariantList goals = m_data.value("goals").toList();
    for (int i = 0; i < goals.size(); ++i) {
        QVariantMap g = goals[i].toMap();
        if (g.value("id").toString() == goalId) { g["done"] = !g.value("done").toBool(); goals[i] = g; }
    }
    m_data["goals"] = goals;
    emit dataChanged();
}
