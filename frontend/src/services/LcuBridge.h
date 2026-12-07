// =============================================================================
//  LcuBridge — ponte REAL (somente leitura) com o cliente local do LoL (LCU)
// =============================================================================
//  • Descobre o lockfile do LeagueClientUx.exe automaticamente (Windows).
//  • Conecta em https://127.0.0.1:<porta> usando Basic Auth ("riot:<senha>").
//  • Faz APENAS chamadas GET (RNF-L05):
//      - GET /lol-gameflow/v1/gameflow-phase
//      - GET /lol-champ-select/v1/session
//  • Emite champSelectUpdated(...) em tempo real para o DraftController e
//    gameEnded() ao fim da partida para sincronizar o histórico.
// =============================================================================
#pragma once

#include "core/ILcuBridge.h"

#include <QByteArray>
#include <QHash>
#include <QNetworkAccessManager>
#include <QString>
#include <QTimer>

class QNetworkReply;

class LcuBridge : public ILcuBridge
{
    Q_OBJECT
public:
    explicit LcuBridge(QObject *parent = nullptr);

    void start() override;
    void stop() override;
    State state() const override { return m_state; }
    void setChampionIdMap(const QHash<int, QString> &idMap) override;

private:
    struct LockfileCreds {
        int port = 0;
        QString password;
        QString protocol;
        bool valid() const { return port > 0 && !password.isEmpty(); }
    };

    void setState(State s);
    void tryDiscover();
    void pollGameflowPhase();
    void pollChampSelect();
    void handleConnectionLost();
    QNetworkReply *lcuGet(const QString &path);

    static LockfileCreds readLockfile();
    static QString findLockfilePath();
    static QString readSharedFile(const QString &path);

    QNetworkAccessManager m_net;
    State m_state = State::Disconnected;
    bool m_running = false;
    bool m_phaseInFlight = false;
    bool m_champSelectInFlight = false;
    bool m_emittedEndOfGame = false;

    int m_port = 0;
    QString m_protocol = QStringLiteral("https");
    QByteArray m_authHeader;

    QHash<int, QString> m_champIdMap;
    QVariantMap m_lastEmittedDraft;

    QTimer m_discoveryTimer;
    QTimer m_phaseTimer;
    QTimer m_champSelectTimer;
};
