#include "MockBackendService.h"

#include <QFile>
#include <QJsonDocument>
#include <QJsonObject>
#include <QTimer>
#include <algorithm>

namespace {
/// Rótulos exibidos para cada arquétipo de composição (RF-D04).
const QList<QPair<QString, QString>> kArchetypes = {
    {"dive", "Dive"}, {"poke", "Poke"}, {"disengage", "Desengaje"}, {"split", "Split Push"}};
const QStringList kRoles = {"Topo", "Selva", "Meio", "Atirador", "Suporte"};
}

MockBackendService::MockBackendService(QObject *parent) : IBackendService(parent)
{
    const QVariantMap t = loadJson(":/mock/teams.json");
    m_teams = t.value("teams").toList();
    m_activeTeamId = t.value("activeTeamId").toString();
}

QVariantMap MockBackendService::loadJson(const QString &resource)
{
    QFile f(resource);
    if (!f.open(QIODevice::ReadOnly))
        return {};
    return QJsonDocument::fromJson(f.readAll()).object().toVariantMap();
}

void MockBackendService::reply(Endpoint ep, const QVariantMap &payload, int delayMs)
{
    QTimer::singleShot(delayMs, this, [this, ep, payload] { emit responseReady(ep, payload); });
}

void MockBackendService::fail(Endpoint ep, const QString &msg, int delayMs)
{
    QTimer::singleShot(delayMs, this, [this, ep, msg] { emit requestFailed(ep, msg); });
}

// ------------------------------------------------------------------ Auth ----
QVariantMap MockBackendService::buildProfile(const QString &nick, const QString &tag,
                                             const QString &region) const
{
    return {{"nick", nick}, {"tag", tag}, {"region", region}, {"level", 999}, {"iconUrl", ""}};
}

void MockBackendService::loginWithCredentials(const QString &email, const QString &password)
{
    if (!email.contains('@') || password.size() < 4) {
        fail(Endpoint::Login, tr("E-mail ou senha inválidos."));
        return;
    }
    // Convenção do mock: e-mails com "novo" simulam primeiro acesso (exige vínculo Riot).
    const bool firstAccess = email.contains("novo");
    m_profile = firstAccess ? QVariantMap{{"email", email}}
                            : buildProfile("Nicktag", "BR1", "BR");
    m_profile["email"] = email;
    reply(Endpoint::Login, {{"profile", m_profile}, {"needsLink", firstAccess}}, 450);
}

void MockBackendService::registerWithCredentials(const QString &email, const QString &password,
                                                 const QString &nick, const QString &tag,
                                                 const QString &region)
{
    if (!email.contains('@')) {
        fail(Endpoint::Register, tr("Informe um e-mail válido."));
        return;
    }
    if (password.size() < 8) {
        fail(Endpoint::Register, tr("A senha deve ter pelo menos 8 caracteres."));
        return;
    }
    if (nick.trimmed().isEmpty() || tag.trimmed().isEmpty()) {
        fail(Endpoint::Register, tr("Informe Nick e Tag da sua conta Riot."));
        return;
    }
    // Mock: cadastro já devolve o perfil vinculado (como o servidor real).
    m_profile = buildProfile(nick.trimmed(), tag.trimmed().remove('#'), region);
    m_profile["email"] = email;
    reply(Endpoint::Register, {{"profile", m_profile}, {"needsLink", false}}, 450);
}

void MockBackendService::restoreSession()
{
    // Modo mock nao persiste sessao entre execucoes (mensagem vazia = silencioso).
    fail(Endpoint::Me, QString(), 0);
}

void MockBackendService::logoutSession()
{
    m_profile.clear();
    reply(Endpoint::Logout, {}, 0);
}

void MockBackendService::linkRiotAccount(const QString &nick, const QString &tag, const QString &region)
{
    if (nick.trimmed().isEmpty() || tag.trimmed().isEmpty()) {
        fail(Endpoint::LinkAccount, tr("Informe Nick e Tag."));
        return;
    }
    const QString email = m_profile.value("email").toString();
    m_profile = buildProfile(nick.trimmed(), tag.trimmed(), region);
    m_profile["email"] = email;
    reply(Endpoint::LinkAccount, {{"profile", m_profile}, {"needsLink", false}}, 400);
}

// ----------------------------------------------------------------- Times ----
void MockBackendService::fetchTeams()
{
    reply(Endpoint::Teams, {{"teams", m_teams}, {"activeTeamId", m_activeTeamId}});
}

void MockBackendService::saveTeam(const QVariantMap &team)
{
    QVariantMap t = team;
    if (t.value("id").toString().isEmpty()) {
        t["id"] = QString("t%1").arg(m_nextTeamId++);
        m_teams.append(t);
    } else {
        for (int i = 0; i < m_teams.size(); ++i)
            if (m_teams[i].toMap().value("id") == t.value("id")) m_teams[i] = t;
    }
    // garante ids estáveis para os membros novos
    QVariantList members = t.value("members").toList();
    for (int i = 0; i < members.size(); ++i) {
        QVariantMap m = members[i].toMap();
        if (m.value("id").toString().isEmpty())
            m["id"] = QString("%1_m%2").arg(t.value("id").toString()).arg(i + 1);
        members[i] = m;
    }
    t["members"] = members;
    for (int i = 0; i < m_teams.size(); ++i)
        if (m_teams[i].toMap().value("id") == t.value("id")) m_teams[i] = t;
    if (m_activeTeamId.isEmpty()) m_activeTeamId = t.value("id").toString();
    reply(Endpoint::SaveTeam, {{"team", t}}, 300);
}

void MockBackendService::deleteTeam(const QString &teamId)
{
    m_teams.erase(std::remove_if(m_teams.begin(), m_teams.end(),
                  [&](const QVariant &v) { return v.toMap().value("id") == teamId; }), m_teams.end());
    if (m_activeTeamId == teamId)
        m_activeTeamId = m_teams.isEmpty() ? QString() : m_teams.first().toMap().value("id").toString();
    reply(Endpoint::DeleteTeam, {{"teamId", teamId}}, 250);
}

void MockBackendService::setActiveTeam(const QString &teamId)
{
    m_activeTeamId = teamId;
    reply(Endpoint::ActiveTeam, {{"activeTeamId", m_activeTeamId}}, 80);
}

void MockBackendService::saveAthleteAccounts(const QString &teamId, const QString &playerId,
                                             const QVariantMap &payload)
{
    const QVariantMap primary = payload.value("primary").toMap();
    const QVariantList altsIn = payload.value("altAccounts").toList();
    QVariantMap updatedTeam;
    QString newPlayerId = playerId;

    for (int i = 0; i < m_teams.size(); ++i) {
        QVariantMap t = m_teams[i].toMap();
        if (t.value("id").toString() != teamId)
            continue;
        QVariantList members = t.value("members").toList();
        for (int j = 0; j < members.size(); ++j) {
            QVariantMap m = members[j].toMap();
            if (m.value("id").toString() != playerId)
                continue;
            if (!primary.value("id").toString().isEmpty())
                newPlayerId = primary.value("id").toString();
            m["id"] = newPlayerId;
            m["nick"] = primary.value("nick").toString().trimmed();
            m["tag"] = primary.value("tag").toString().trimmed();
            QVariantList normAlts;
            for (int k = 0; k < altsIn.size(); ++k) {
                QVariantMap a = altsIn[k].toMap();
                if (a.value("id").toString().isEmpty())
                    a["id"] = QString("%1_alt%2").arg(newPlayerId).arg(k + 1);
                if (a.value("rank").toString().isEmpty())
                    a["rank"] = QStringLiteral("Sem elo");
                normAlts.append(a);
            }
            m["altAccounts"] = normAlts;
            members[j] = m;
            break;
        }
        t["members"] = members;
        m_teams[i] = t;
        updatedTeam = t;
        break;
    }
    reply(Endpoint::SaveAthleteAccounts, {{"team", updatedTeam}, {"playerId", newPlayerId}}, 220);
}

// -------------------------------------------------------------- Análise -----
void MockBackendService::fetchTeamAnalysis(const QString &teamId, const QString &season)
{
    Q_UNUSED(teamId)
    QVariantMap data = loadJson(":/mock/analysis.json");
    const QString sKey = season.trimmed().isEmpty() ? QStringLiteral("2026") : season.trimmed();
    data["season"] = sKey;
    data["seasonLabel"] = sKey == QStringLiteral("all") ? QStringLiteral("Todas as temporadas")
                                                        : (QStringLiteral("Temporada ") + sKey);
    data["availableSeasons"] = QStringList{QStringLiteral("2026"), QStringLiteral("2025")};
    data["totalTeamMatches"] = 26;
    data["totalSoloMatches"] = 48;

    QVariantMap stats = data.value("stats").toMap();
    QVariantList memberLosses;
    const QVariantList members = data.value("members").toList();
    for (int i = 0; i < members.size(); ++i) {
        const QVariantMap m = members.at(i).toMap();
        QVariantList worst = {
            QVariantMap{{"champion", "Fiora"}, {"championKey", "Fiora"}, {"championName", "Fiora"},
                        {"games", 12}, {"wins", 3}, {"losses", 9}, {"winRate", 25.0}, {"kda", 1.8}},
            QVariantMap{{"champion", "Gwen"}, {"championKey", "Gwen"}, {"championName", "Gwen"},
                        {"games", 8}, {"wins", 3}, {"losses", 5}, {"winRate", 37.5}, {"kda", 2.1}},
        };
        memberLosses.append(QVariantMap{
            {"id", m.value("id")},
            {"nick", m.value("nick")},
            {"role", m.value("role")},
            {"rank", m.value("rank")},
            {"games", 34},
            {"losses", 14},
            {"winRate", m.value("winRate")},
            {"worstOverall", worst},
            {"worstInTeam", worst},
        });
    }
    stats["memberChampionLosses"] = memberLosses;
    data["stats"] = stats;
    reply(Endpoint::TeamAnalysis, data, 350);
}

void MockBackendService::fetchPlayerStats(const QString &teamId, const QString &playerId,
                                          const QString &season)
{
    Q_UNUSED(teamId)
    const QVariantMap all = loadJson(":/mock/players.json");
    QVariantMap p = all.value(playerId).toMap();
    if (p.isEmpty() && !all.isEmpty()) {
        const QStringList keys = all.keys();
        p = all.value(keys.at(qHash(playerId) % keys.size())).toMap();
    }
    p["id"] = playerId;
    p["season"] = season.trimmed().isEmpty() ? QStringLiteral("2026") : season.trimmed();
    p["games"] = 42;
    p["wins"] = 26;
    p["losses"] = 16;
    p["winRate"] = 61.9;
    QVariantList mostLost = {
        QVariantMap{{"champion", "Fiora"}, {"championKey", "Fiora"}, {"championName", "Fiora"},
                    {"games", 14}, {"wins", 4}, {"losses", 10}, {"winRate", 28.6}, {"kda", 1.9}},
        QVariantMap{{"champion", "Gwen"}, {"championKey", "Gwen"}, {"championName", "Gwen"},
                    {"games", 7}, {"wins", 3}, {"losses", 4}, {"winRate", 42.9}, {"kda", 2.3}},
    };
    p["mostLostChampions"] = mostLost;
    reply(Endpoint::PlayerStats, p, 220);
}

// ---------------------------------------------------------------- Draft -----
void MockBackendService::fetchDraftCatalog()
{
    fail(Endpoint::DraftCatalog,
         tr("Draft offline indisponível: conecte o launcher à API (LIDER_API_URL) para usar o catálogo real."),
         120);
}

void MockBackendService::analyzeDraft(const QString &teamId, const QVariantMap &draft)
{
    Q_UNUSED(teamId)
    Q_UNUSED(draft)
    fail(Endpoint::DraftAnalysis,
         tr("Análise de draft requer conexão com a API real (LIDER_API_URL)."),
         80);
}

QVariantMap MockBackendService::computeDraftAnalysis(const QVariantMap &draft) const
{
    // Índice id -> campeão
    QHash<QString, QVariantMap> byId;
    for (const QVariant &v : m_catalog.value("champions").toList())
        byId.insert(v.toMap().value("id").toString(), v.toMap());

    auto sideIds = [&](const QString &side, const QString &kind) {
        QStringList out;
        for (const QVariant &v : draft.value(side).toMap().value(kind).toList())
            if (!v.toString().isEmpty()) out << v.toString();
        return out;
    };
    // Soma as tags táticas de uma lista de campeões
    auto sumTags = [&](const QStringList &ids) {
        QHash<QString, double> s;
        for (const QString &id : ids)
            for (auto it = byId[id].value("tags").toMap().cbegin(); it != byId[id].value("tags").toMap().cend(); ++it)
                s[it.key()] += it.value().toDouble();
        return s;
    };
    auto classify = [&](const QStringList &ids, QVariantList *bars, QString *label, int *confidence, QString *key) {
        const auto sums = sumTags(ids);
        double total = 0;
        for (const auto &a : kArchetypes) total += sums.value(a.first);
        QString best; double bestV = -1;
        for (const auto &a : kArchetypes) {
            const double pct = total > 0 ? 100.0 * sums.value(a.first) / total : 0;
            if (bars) bars->append(QVariantMap{{"key", a.first}, {"label", a.second}, {"value", qRound(pct)}});
            if (pct > bestV) { bestV = pct; best = a.first; *label = a.second; }
        }
        *key = best;
        *confidence = ids.isEmpty() ? 0 : qMin(95, qRound(bestV * (0.55 + 0.09 * ids.size())));
    };

    const QStringList allyPicks = sideIds("ally", "picks"), enemyPicks = sideIds("enemy", "picks");
    const QStringList taken = allyPicks + enemyPicks + sideIds("ally", "bans") + sideIds("enemy", "bans");

    QVariantMap out{{"seq", draft.value("seq")}};
    QVariantList bars; QString label = "—", key; int conf = 0;
    classify(allyPicks, &bars, &label, &conf, &key);
    out["allyType"] = allyPicks.isEmpty() ? QString("—") : label;
    out["allyTypeKey"] = allyPicks.isEmpty() ? QString() : key;
    out["confidence"] = conf;
    out["bars"] = bars;

    QString eLabel = "—", eKey; int eConf = 0;
    classify(enemyPicks, nullptr, &eLabel, &eConf, &eKey);
    out["enemyType"] = enemyPicks.isEmpty() ? QString("—") : eLabel;
    out["enemyConfidence"] = eConf;

    // --- Pontos fortes / atenção (regras simples; o backend real usa a tabela de tags) ---
    const auto sums = sumTags(allyPicks);
    QVariantList strengths, warnings, insights;
    if (!allyPicks.isEmpty()) {
        if (sums.value("dive") >= 25) strengths << "Excelente engage";
        if (sums.value("dive") + sums.value("disengage") >= 35) strengths << "Boa sinergia de lutas";
        if (sums.value("split") >= 8) strengths << "Controle de mapa";
        if (sums.value("poke") >= 15) strengths << "Dano à distância consistente";
        if (sums.value("disengage") >= 12) strengths << "Boa capacidade de desengajar";
        if (sums.value("poke") < 8) warnings << "Pouca wave clear";
        if (sums.value("disengage") < 8) warnings << "Pouco desengaje";
        if (sums.value("dive") >= 25) warnings << "Dependência de engage";
        insights << QVariantMap{{"level", "ok"}, {"text", out["allyType"].toString() + " em formação com " + QString::number(conf) + "% de confiança."}};
        if (sums.value("disengage") < 8)
            insights << QVariantMap{{"level", "info"}, {"text", "Considere adicionar mais controle de grupo e desengaje."}};
    }
    if (!enemyPicks.isEmpty() && eKey == "poke")
        insights << QVariantMap{{"level", "warn"}, {"text", "O inimigo mostra tendência a composições de lutas prolongadas e poke."}};
    out["strengths"] = strengths; out["warnings"] = warnings; out["insights"] = insights;

    // --- Sugestões: prioriza a função ainda vazia + afinidade com o arquétipo + conforto do time ---
    QStringList freeRoles;
    const QVariantList picks = draft.value("ally").toMap().value("picks").toList();
    for (int i = 0; i < picks.size() && i < kRoles.size(); ++i)
        if (picks[i].toString().isEmpty()) freeRoles << kRoles[i];
    QList<QPair<double, QVariantMap>> ranked;
    for (const QVariant &v : m_catalog.value("champions").toList()) {
        const QVariantMap c = v.toMap();
        if (taken.contains(c.value("id").toString())) continue;
        if (!freeRoles.isEmpty() && !freeRoles.contains(c.value("role").toString())) continue;
        double score = c.value("winRate").toDouble();
        if (!key.isEmpty()) score += 2.0 * c.value("tags").toMap().value(key).toDouble();
        if (sums.value("disengage") < 8) score += 1.5 * c.value("tags").toMap().value("disengage").toDouble();
        ranked.append({score, c});
    }
    std::sort(ranked.begin(), ranked.end(), [](auto &a, auto &b) { return a.first > b.first; });
    QVariantList sug;
    for (int i = 0; i < qMin(5, int(ranked.size())); ++i) sug << ranked[i].second;
    out["suggestions"] = sug;
    return out;
}

// --------------------------------------------------------------- Treino -----
void MockBackendService::fetchTraining(const QString &teamId, const QString &playerId,
                                       const QString &season)
{
    Q_UNUSED(teamId)
    Q_UNUSED(playerId)
    Q_UNUSED(season)
    reply(Endpoint::Training, loadJson(":/mock/training.json"), 250);
}

void MockBackendService::syncAthleteTraining(const QString &teamId, const QString &playerId,
                                             const QString &season)
{
    Q_UNUSED(teamId)
    Q_UNUSED(playerId)
    Q_UNUSED(season)
    reply(Endpoint::SyncAthleteTraining, loadJson(":/mock/training.json"), 300);
}

void MockBackendService::syncMatchHistory(const QString &teamId, const QString &season, bool deep)
{
    Q_UNUSED(deep)
    reply(Endpoint::SyncHistory,
          {{"teamId", teamId},
           {"season", season.isEmpty() ? QStringLiteral("2026") : season},
           {"syncedNew", 0},
           {"syncedSoloNew", 0},
           {"totalMatches", 26},
           {"totalSoloMatches", 48},
           {"hasMoreSeasonHistory", false},
           {"rateLimited", false}},
          350);
}

void MockBackendService::fetchMatches(const QString &teamId, int offset, int limit, const QString &season)
{
    Q_UNUSED(teamId)
    Q_UNUSED(season)
    const int total = 26;
    const int safeOffset = qMax(0, offset);
    const int safeLimit = qBound(1, limit, 20);
    const QStringList queues = {"Ranqueada Flex", "Normal (Escolha alternada)", "Ranqueada Solo/Duo"};
    const QStringList champs = {"Aatrox", "LeeSin", "Orianna", "Jinx", "Nautilus"};
    const QStringList roles = {"Top", "Jungle", "Mid", "ADC", "Sup"};

    QVariantList items;
    for (int i = safeOffset; i < qMin(total, safeOffset + safeLimit); ++i) {
        const bool win = (i % 4) != 1;
        const QString qName = queues.at(i % queues.size());
        const int together = (qName == "Ranqueada Solo/Duo") ? 2 : (2 + (i % 4));
        QVariantList tm;
        for (int m = 0; m < together; ++m) {
            const QString ck = champs.at((i + m) % champs.size());
            tm.append(QVariantMap{
                {"puuid", QString("p%1").arg(m + 1)},
                {"nick", QString("Player%1").arg(m + 1)},
                {"tag", "BR1"},
                {"role", roles.at(m)},
                {"championKey", ck},
                {"championName", ck},
                {"championIcon", QString("https://ddragon.leagueoflegends.com/cdn/15.15.1/img/champion/%1.png").arg(ck)},
                {"kills", 3 + ((i + m) % 8)},
                {"deaths", 1 + ((i + m) % 5)},
                {"assists", 5 + ((i + m) % 10)},
            });
        }
        items.append(QVariantMap{
            {"id", QString("MOCK_MATCH_%1").arg(1000 + i)},
            {"queueId", qName == "Ranqueada Solo/Duo" ? 420 : (qName == "Ranqueada Flex" ? 440 : 400)},
            {"queueName", qName},
            {"patch", "15.15"},
            {"date", QString("%1/11/2026 21:%2").arg(28 - (i % 20), 2, 10, QChar('0')).arg(10 + (i % 45), 2, 10, QChar('0'))},
            {"duration", QString("%1:%2").arg(26 + (i % 14)).arg(12 + (i % 40), 2, 10, QChar('0'))},
            {"durationSec", (26 + (i % 14)) * 60 + 12},
            {"allySide", 100},
            {"win", win},
            {"togetherCount", together},
            {"allyKills", 28 + (i % 15)},
            {"allyDeaths", 18 + (i % 14)},
            {"allyAssists", 46 + (i % 20)},
            {"allyGold", 58400 + i * 350},
            {"teamMembers", tm},
        });
    }

    reply(Endpoint::MatchList,
          {{"matches", items},
           {"total", total},
           {"offset", safeOffset},
           {"limit", safeLimit},
           {"hasMore", (safeOffset + items.size()) < total}},
          180);
}

void MockBackendService::fetchMatchDetail(const QString &teamId, const QString &matchId)
{
    Q_UNUSED(teamId)
    const QStringList blueChamps = {"Aatrox", "LeeSin", "Orianna", "Jinx", "Nautilus"};
    const QStringList redChamps = {"Camille", "Viego", "Sylas", "Kaisa", "Rell"};
    const QStringList roles = {"Top", "Jungle", "Mid", "ADC", "Sup"};
    const QStringList elos = {"Diamante II", "Mestre", "Diamante III", "Esmeralda I", "Platina I"};
    const QList<int> sampleItems = {3071, 3153, 3031, 3089, 3157, 3111, 3340};

    auto makeItemList = [&](int offset) {
        QVariantList list;
        for (int k = 0; k < 7; ++k) {
            const int iid = sampleItems.at((k + offset) % sampleItems.size());
            list.append(QVariantMap{
                {"id", iid},
                {"iconUrl", QString("https://ddragon.leagueoflegends.com/cdn/15.15.1/img/item/%1.png").arg(iid)},
            });
        }
        return list;
    };

    QVariantList skillOrder;
    const QStringList skillPattern = {"Q","W","E","Q","Q","R","Q","W","Q","W","R","W","W","E","E","R","E","E"};
    for (const QString &s : skillPattern) skillOrder.append(s);

    QVariantList abilities;
    for (const QString &slot : {"Q", "W", "E", "R"})
        abilities.append(QVariantMap{{"slot", slot}, {"name", "Habilidade " + slot}, {"iconUrl", ""}});

    QVariantList itemTimeline = {
        QVariantMap{{"timestampSec", 5}, {"timeLabel", "00:05"}, {"items", QVariantList{
            QVariantMap{{"id", 1055}, {"iconUrl", "https://ddragon.leagueoflegends.com/cdn/15.15.1/img/item/1055.png"}},
            QVariantMap{{"id", 2003}, {"iconUrl", "https://ddragon.leagueoflegends.com/cdn/15.15.1/img/item/2003.png"}},
        }}},
        QVariantMap{{"timestampSec", 390}, {"timeLabel", "06:30"}, {"items", QVariantList{
            QVariantMap{{"id", 1001}, {"iconUrl", "https://ddragon.leagueoflegends.com/cdn/15.15.1/img/item/1001.png"}},
            QVariantMap{{"id", 3071}, {"iconUrl", "https://ddragon.leagueoflegends.com/cdn/15.15.1/img/item/3071.png"}},
        }}},
        QVariantMap{{"timestampSec", 940}, {"timeLabel", "15:40"}, {"items", QVariantList{
            QVariantMap{{"id", 3111}, {"iconUrl", "https://ddragon.leagueoflegends.com/cdn/15.15.1/img/item/3111.png"}},
            QVariantMap{{"id", 3153}, {"iconUrl", "https://ddragon.leagueoflegends.com/cdn/15.15.1/img/item/3153.png"}},
        }}},
    };

    QVariantList participants;
    for (int i = 0; i < 10; ++i) {
        const bool blue = (i < 5);
        const int idx = i % 5;
        const QString ck = blue ? blueChamps.at(idx) : redChamps.at(idx);
        const QString nick = blue ? QString("Player%1").arg(idx + 1) : QString("Rival%1").arg(idx + 1);
        participants.append(QVariantMap{
            {"participantId", i + 1},
            {"puuid", QString(blue ? "p%1" : "r%1").arg(idx + 1)},
            {"nick", nick},
            {"tag", "BR1"},
            {"displayName", nick + "#BR1"},
            {"side", blue ? 100 : 200},
            {"lane", roles.at(idx)},
            {"win", blue},
            {"elo", elos.at(idx)},
            {"partyId", blue && idx < 3 ? 1 : (!blue && idx >= 3 ? 2 : 0)},
            {"isTeamMember", blue && idx < 3},
            {"championId", 100 + i},
            {"championKey", ck},
            {"championName", ck},
            {"championIcon", QString("https://ddragon.leagueoflegends.com/cdn/15.15.1/img/champion/%1.png").arg(ck)},
            {"level", 16 + (idx % 3)},
            {"kills", blue ? (4 + idx * 2) : (2 + idx)},
            {"deaths", blue ? (2 + (idx % 3)) : (5 + idx)},
            {"assists", blue ? (8 + idx * 2) : (4 + idx)},
            {"killParticipation", blue ? (48 + idx * 6) : (35 + idx * 5)},
            {"cs", idx == 4 ? 48 : (210 + idx * 24)},
            {"gold", 11200 + idx * 1450},
            {"visionScore", idx == 4 ? 86 : (26 + idx * 5)},
            {"wardsPlaced", idx == 4 ? 34 : 11},
            {"wardsKilled", idx == 4 ? 12 : 4},
            {"controlWards", idx == 4 ? 7 : 2},
            {"damageToChampions", 14500 + idx * 6800},
            {"damageToStructures", 2400 + idx * 1500},
            {"damageToObjectives", 6500 + (idx == 1 ? 19000 : idx * 2200)},
            {"spells", QVariantList{
                QVariantMap{{"id", 4}, {"name", "Flash"}, {"iconUrl", "https://ddragon.leagueoflegends.com/cdn/15.15.1/img/spell/SummonerFlash.png"}},
                QVariantMap{{"id", 12}, {"name", "Teleporte"}, {"iconUrl", "https://ddragon.leagueoflegends.com/cdn/15.15.1/img/spell/SummonerTeleport.png"}},
            }},
            {"runes", QVariantMap{
                {"keystoneName", "Conquistador"},
                {"keystoneIcon", "https://ddragon.leagueoflegends.com/cdn/img/perk-images/Styles/Precision/Conqueror/Conqueror.png"},
                {"subStyleName", "Determinação"},
                {"subStyleIcon", "https://ddragon.leagueoflegends.com/cdn/img/perk-images/Styles/7204_Resolve.png"},
            }},
            {"items", makeItemList(i)},
            {"itemTimeline", itemTimeline},
            {"skillOrder", skillOrder},
            {"abilities", abilities},
        });
    }

    QVariantList goldSeries = {0, 220, -410, 680, 1450, 920, -640, 1850, 3200, 4100, 5600};
    QVariantList blueBans, redBans;
    for (const QString &ck : {"Zed", "Yasuo", "Blitzcrank", "Darius", "Draven"})
        blueBans.append(QVariantMap{{"championName", ck}, {"iconUrl", QString("https://ddragon.leagueoflegends.com/cdn/15.15.1/img/champion/%1.png").arg(ck)}});
    for (const QString &ck : {"Leona", "Thresh", "Ahri", "Graves", "Jax"})
        redBans.append(QVariantMap{{"championName", ck}, {"iconUrl", QString("https://ddragon.leagueoflegends.com/cdn/15.15.1/img/champion/%1.png").arg(ck)}});

    QVariantMap detail{
        {"id", matchId},
        {"queueId", 440},
        {"queueName", "Ranqueada Flex"},
        {"patch", "15.15"},
        {"date", "25/11/2026 22:19"},
        {"duration", "32:45"},
        {"durationSec", 1965},
        {"allySide", 100},
        {"win", true},
        {"teams", QVariantMap{
            {"100", QVariantMap{
                {"side", 100}, {"label", "TIME AZUL"}, {"win", true},
                {"kills", 40}, {"deaths", 20}, {"assists", 60}, {"totalGold", 64800},
                {"objectives", QVariantMap{{"towers", 9}, {"inhibitors", 2}, {"barons", 1}, {"dragons", 3}, {"voidgrubs", 5}, {"heralds", 1}}},
                {"bans", blueBans},
            }},
            {"200", QVariantMap{
                {"side", 200}, {"label", "TIME VERMELHO"}, {"win", false},
                {"kills", 20}, {"deaths", 40}, {"assists", 30}, {"totalGold", 51200},
                {"objectives", QVariantMap{{"towers", 3}, {"inhibitors", 0}, {"barons", 0}, {"dragons", 1}, {"voidgrubs", 1}, {"heralds", 0}}},
                {"bans", redBans},
            }},
        }},
        {"participants", participants},
        {"goldDiffSeries", goldSeries},
    };
    reply(Endpoint::MatchDetail, detail, 160);
}

void MockBackendService::fetchTeamSummary(const QString &teamId, const QString &season)
{
    Q_UNUSED(season)
    const QVariantMap analysis = loadJson(":/mock/analysis.json");
    const QVariantMap gen = analysis.value("general").toMap();
    QVariantList recent;
    const QVariantList rawMatches = gen.value("matches").toList();
    for (int i = 0; i < rawMatches.size(); ++i) {
        QVariantMap m = rawMatches.at(i).toMap();
        m["id"] = QString("MOCK_MATCH_%1").arg(1000 + i);
        m["win"] = (m.value("result").toString() == "Vitória");
        recent.append(m);
    }
    reply(Endpoint::TeamSummary,
          {{"teamId", teamId},
           {"totalMatches", 26},
           {"wins", 17},
           {"winRate", 65.4},
           {"updatedAt", analysis.value("updatedAt")},
           {"groups", gen.value("groups")},
           {"recentMatches", recent}},
          180);
}
