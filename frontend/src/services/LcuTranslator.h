// =============================================================================
//  LcuTranslator — tradução pura do JSON /lol-champ-select/v1/session da LCU
// =============================================================================
//  Converte o payload nativo do cliente local do League of Legends para o
//  formato padronizado do DraftController:
//    { phase, step, timer,
//      ally:  { bans[5], picks[5] },
//      enemy: { bans[5], picks[5] } }
// =============================================================================
#pragma once

#include <QHash>
#include <QJsonObject>
#include <QString>
#include <QVariantMap>

class LcuTranslator
{
public:
    static QVariantMap translateChampSelect(const QJsonObject &session,
                                            const QHash<int, QString> &idByNumeric);
};
