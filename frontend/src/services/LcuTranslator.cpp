#include "LcuTranslator.h"

#include <QJsonArray>
#include <QStringList>

namespace {

int positionToSlot(const QString &pos)
{
    const QString p = pos.trimmed().toLower();
    if (p == QLatin1String("top")) return 0;
    if (p == QLatin1String("jungle")) return 1;
    if (p == QLatin1String("middle") || p == QLatin1String("mid")) return 2;
    if (p == QLatin1String("bottom") || p == QLatin1String("adc")) return 3;
    if (p == QLatin1String("utility") || p == QLatin1String("support") || p == QLatin1String("sup")) return 4;
    return -1;
}

QString mapChampionId(int numericId, const QHash<int, QString> &idByNumeric)
{
    if (numericId <= 0)
        return {};
    const auto it = idByNumeric.constFind(numericId);
    if (it != idByNumeric.cend() && !it.value().isEmpty())
        return it.value();
    // Fallback numérico: o motor real de draft no backend também resolve numericId!
    return QString::number(numericId);
}

void appendUniqueBan(QStringList &bans, const QString &cid)
{
    if (cid.isEmpty() || bans.contains(cid))
        return;
    for (int i = 0; i < bans.size(); ++i) {
        if (bans[i].isEmpty()) {
            bans[i] = cid;
            return;
        }
    }
}

void assignPick(QStringList &picks, int preferredSlot, const QString &cid)
{
    if (cid.isEmpty())
        return;
    if (preferredSlot >= 0 && preferredSlot < picks.size() && picks[preferredSlot].isEmpty()) {
        picks[preferredSlot] = cid;
        return;
    }
    for (int i = 0; i < picks.size(); ++i) {
        if (picks[i].isEmpty()) {
            picks[i] = cid;
            return;
        }
    }
}

} // namespace

QVariantMap LcuTranslator::translateChampSelect(const QJsonObject &session,
                                                const QHash<int, QString> &idByNumeric)
{
    QStringList allyBans{"", "", "", "", ""};
    QStringList enemyBans{"", "", "", "", ""};
    QStringList allyPicks{"", "", "", "", ""};
    QStringList enemyPicks{"", "", "", "", ""};

    // 1) Bans já consolidados pelo cliente
    const QJsonObject bansObj = session.value(QStringLiteral("bans")).toObject();
    for (const QJsonValue &v : bansObj.value(QStringLiteral("myTeamBans")).toArray())
        appendUniqueBan(allyBans, mapChampionId(v.toInt(), idByNumeric));
    for (const QJsonValue &v : bansObj.value(QStringLiteral("theirTeamBans")).toArray())
        appendUniqueBan(enemyBans, mapChampionId(v.toInt(), idByNumeric));

    // 2) Ações (bans em andamento/concluídos + contagem de passos do draft)
    int completedSteps = 0;
    const QJsonArray actionGroups = session.value(QStringLiteral("actions")).toArray();
    for (const QJsonValue &groupVal : actionGroups) {
        for (const QJsonValue &actVal : groupVal.toArray()) {
            const QJsonObject act = actVal.toObject();
            const QString type = act.value(QStringLiteral("type")).toString();
            const bool completed = act.value(QStringLiteral("completed")).toBool();
            const bool inProgress = act.value(QStringLiteral("isInProgress")).toBool();
            const int champNum = act.value(QStringLiteral("championId")).toInt();

            if ((type == QLatin1String("ban") || type == QLatin1String("pick")) && completed)
                ++completedSteps;

            if (type == QLatin1String("ban") && champNum > 0 && (completed || inProgress)) {
                const QString cid = mapChampionId(champNum, idByNumeric);
                if (act.value(QStringLiteral("isAllyAction")).toBool())
                    appendUniqueBan(allyBans, cid);
                else
                    appendUniqueBan(enemyBans, cid);
            }
        }
    }

    // 3) Picks do time aliado (respeita assignedPosition: Top/Jungle/Mid/ADC/Sup)
    const QJsonArray myTeam = session.value(QStringLiteral("myTeam")).toArray();
    for (const QJsonValue &v : myTeam) {
        const QJsonObject p = v.toObject();
        int champNum = p.value(QStringLiteral("championId")).toInt();
        if (champNum <= 0)
            champNum = p.value(QStringLiteral("championPickIntent")).toInt();
        const QString cid = mapChampionId(champNum, idByNumeric);
        const int slot = positionToSlot(p.value(QStringLiteral("assignedPosition")).toString());
        assignPick(allyPicks, slot, cid);
    }

    // 4) Picks do time inimigo (capturados em tempo real assim que aparecem na LCU)
    const QJsonArray theirTeam = session.value(QStringLiteral("theirTeam")).toArray();
    for (int i = 0; i < theirTeam.size() && i < 5; ++i) {
        const QJsonObject p = theirTeam.at(i).toObject();
        const int champNum = p.value(QStringLiteral("championId")).toInt();
        const QString cid = mapChampionId(champNum, idByNumeric);
        const int slot = positionToSlot(p.value(QStringLiteral("assignedPosition")).toString());
        assignPick(enemyPicks, slot >= 0 ? slot : i, cid);
    }

    // 5) Fase e cronômetro da seleção
    const QJsonObject timerObj = session.value(QStringLiteral("timer")).toObject();
    const QString phase = timerObj.value(QStringLiteral("phase")).toString(QStringLiteral("BAN_PICK"));
    const double msLeft = timerObj.value(QStringLiteral("adjustedTimeLeftInPhase")).toDouble(0.0);
    const int secLeft = qMax(0, qRound(msLeft / 1000.0));

    return QVariantMap{
        {QStringLiteral("phase"), phase},
        {QStringLiteral("step"), qBound(0, completedSteps, 20)},
        {QStringLiteral("timer"), secLeft},
        {QStringLiteral("ally"), QVariantMap{
            {QStringLiteral("bans"), QVariant(allyBans)},
            {QStringLiteral("picks"), QVariant(allyPicks)},
        }},
        {QStringLiteral("enemy"), QVariantMap{
            {QStringLiteral("bans"), QVariant(enemyBans)},
            {QStringLiteral("picks"), QVariant(enemyPicks)},
        }},
    };
}
