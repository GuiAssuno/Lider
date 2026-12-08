// =============================================================================
//  TrainingController — diagnósticos, metas e evolução (RF-T01..T03)
// =============================================================================
#pragma once

#include "BaseController.h"
#include <QString>
#include <QVariantMap>

class TrainingController : public BaseController
{
    Q_OBJECT
    Q_PROPERTY(QVariantMap data READ data NOTIFY dataChanged)
    Q_PROPERTY(QString selectedPlayerId READ selectedPlayerId NOTIFY selectedPlayerIdChanged)
    Q_PROPERTY(QString season READ season NOTIFY seasonChanged)
    Q_PROPERTY(bool syncing READ syncing NOTIFY syncingChanged)
    Q_PROPERTY(QString syncStatus READ syncStatus NOTIFY syncingChanged)
public:
    explicit TrainingController(IBackendService *backend, QObject *parent = nullptr);
    QVariantMap data() const { return m_data; }
    QString selectedPlayerId() const { return m_selectedPlayerId; }
    QString season() const { return m_season; }
    bool syncing() const { return m_syncing; }
    QString syncStatus() const { return m_syncStatus; }

    void setTeamId(const QString &id);
    void setSeason(const QString &season);

    Q_INVOKABLE void ensureLoaded();
    Q_INVOKABLE void reload();
    Q_INVOKABLE void selectPlayer(const QString &playerId);
    Q_INVOKABLE void syncSelectedPlayer();
    /// Marca/desmarca meta localmente.
    Q_INVOKABLE void toggleGoal(const QString &goalId);

signals:
    void dataChanged();
    void selectedPlayerIdChanged();
    void seasonChanged();
    void syncingChanged();

private:
    QString m_teamId;
    QString m_selectedPlayerId;
    QString m_season;
    QVariantMap m_data;
    bool m_loaded = false;
    bool m_syncing = false;
    QString m_syncStatus;
};
