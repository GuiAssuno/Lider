#include "AppController.h"

#include <QFileInfo>
#include <QSettings>

AppController::AppController(IBackendService *backend, ILcuBridge *lcu, QObject *parent)
    : BaseController(backend, parent), m_lcu(lcu)
{
    connect(backend, &IBackendService::responseReady, this, &AppController::onResponse);
    connect(backend, &IBackendService::requestFailed, this, &AppController::onFailure);
    connect(backend, &IBackendService::sessionExpired, this, &AppController::onSessionExpired);

    // Estado da ponte LCU -> UI (RF-L11)
    connect(lcu, &ILcuBridge::stateChanged, this, &AppController::lcuStateChanged);
    // Fim de partida -> sincroniza histórico da equipe ativa (RF-L12)
    connect(lcu, &ILcuBridge::gameEnded, this, [this] {
        if (m_activeTeamId.isEmpty()) return;
        emit toast(tr("Partida encerrada — sincronizando histórico da equipe…"));
        this->backend()->syncMatchHistory(m_activeTeamId);
    });
}

QString AppController::version() const { return QStringLiteral(LIDER_VERSION); }

QVariantMap AppController::activeTeam() const
{
    for (const QVariant &v : m_teams)
        if (v.toMap().value("id").toString() == m_activeTeamId) return v.toMap();
    return {};
}

QString AppController::lcuState() const
{
    switch (m_lcu->state()) {
    case ILcuBridge::State::Connected:   return "connected";
    case ILcuBridge::State::ChampSelect: return "champSelect";
    case ILcuBridge::State::InGame:      return "inGame";
    case ILcuBridge::State::EndOfGame:   return "endOfGame";
    default:                             return "disconnected";
    }
}

// ------------------------------------------------------------------ Sessão --
void AppController::login(const QString &email, const QString &password)
{
    setError({}); setLoading(true);
    backend()->loginWithCredentials(email.trimmed(), password);
}

void AppController::registerAccount(const QString &email, const QString &password,
                                    const QString &nick, const QString &tag, const QString &region)
{
    setError({});
    const QString cleanNick = nick.trimmed();
    const QString cleanTag = tag.trimmed().remove('#');
    if (!email.contains('@')) { setError(tr("Informe um e-mail válido.")); return; }
    if (password.size() < 8) { setError(tr("A senha deve ter pelo menos 8 caracteres.")); return; }
    if (cleanNick.isEmpty() || cleanTag.isEmpty()) {
        setError(tr("Informe o Nick e a Tag da sua conta Riot."));
        return;
    }
    setLoading(true);
    backend()->registerWithCredentials(email.trimmed(), password, cleanNick, cleanTag, region);
}

void AppController::restoreSession()
{
    if (m_restoringSession || m_authenticated) return;
    m_restoringSession = true;
    emit restoringSessionChanged();
    setError({});
    setLoading(true);
    backend()->restoreSession();
}

void AppController::linkAccount(const QString &nick, const QString &tag, const QString &region)
{
    setError({}); setLoading(true);
    backend()->linkRiotAccount(nick, tag, region);
}

void AppController::logout()
{
    backend()->logoutSession();
    clearSessionLocal();
}

void AppController::clearSessionLocal()
{
    m_lcu->stop();
    if (m_restoringSession) {
        m_restoringSession = false;
        emit restoringSessionChanged();
    }
    setLoading(false);
    m_authenticated = false;
    m_needsLink = false;
    m_profile.clear();
    m_teams.clear();
    m_activeTeamId.clear();
    QSettings().remove("session/activeTeamId");
    emit authenticatedChanged();
    emit needsAccountLinkChanged();
    emit profileChanged();
    emit teamsChanged();
    emit activeTeamChanging({});
    emit activeTeamIdChanged();
}

void AppController::onSessionExpired(const QString &message)
{
    clearSessionLocal();
    const QString msg = message.isEmpty() ? tr("Sessão expirada. Faça login novamente.") : message;
    setError(msg);
    emit toast(msg);
}

void AppController::navigate(const QString &route)
{
    if (route == m_route) return;
    m_route = route;
    emit routeChanged();
}

// ------------------------------------------------------------------- Times --
void AppController::refreshTeams() { backend()->fetchTeams(); }

QString AppController::validateLogo(const QUrl &fileUrl) const
{
    if (!fileUrl.isValid() || fileUrl.isEmpty()) return {};
    if (!fileUrl.isLocalFile()) return {};
    const QFileInfo fi(fileUrl.toLocalFile());
    const QString ext = fi.suffix().toLower();
    if (!QStringList{"png", "jpg", "jpeg", "webp"}.contains(ext))
        return tr("Formato inválido. Use PNG, JPG ou WebP.");
    if (fi.size() > 2 * 1024 * 1024)
        return tr("A imagem excede o limite de 2 MB.");
    return {};
}

QString AppController::saveTeam(const QVariantMap &team)
{
    if (team.value("name").toString().trimmed().isEmpty()) return tr("Informe o nome do time.");
    const QString tag = team.value("tag").toString().trimmed();
    if (tag.size() < 2 || tag.size() > 5) return tr("A abreviação deve ter de 2 a 5 caracteres.");
    const QVariantList members = team.value("members").toList();
    int valid = 0;
    for (const QVariant &m : members)
        if (!m.toMap().value("nick").toString().trimmed().isEmpty()) ++valid;
    if (valid < 2) return tr("Um time precisa de pelo menos 2 jogadores.");   // RF-L09 (sem limite máximo)
    const QString logoErr = validateLogo(QUrl(team.value("logoPath").toString()));
    if (!logoErr.isEmpty()) return logoErr;

    setLoading(true);
    backend()->saveTeam(team);
    return {};
}

QString AppController::saveAthleteAccounts(const QString &teamId, const QString &playerId,
                                           const QVariantMap &payload)
{
    if (teamId.trimmed().isEmpty() || playerId.trimmed().isEmpty())
        return tr("Selecione um atleta válido do time.");

    const QVariantMap primary = payload.value("primary").toMap();
    const QString pNick = primary.value("nick").toString().trimmed();
    QString pTag = primary.value("tag").toString().trimmed();
    pTag.remove('#');
    if (pNick.isEmpty() || pTag.isEmpty())
        return tr("Informe o Nick e a Tag da conta principal.");

    QVariantMap cleanPrimary = primary;
    cleanPrimary["nick"] = pNick;
    cleanPrimary["tag"] = pTag;

    QVariantList cleanAlts;
    const QVariantList rawAlts = payload.value("altAccounts").toList();
    for (const QVariant &v : rawAlts) {
        QVariantMap a = v.toMap();
        const QString aNick = a.value("nick").toString().trimmed();
        QString aTag = a.value("tag").toString().trimmed();
        aTag.remove('#');
        if (aNick.isEmpty() && aTag.isEmpty())
            continue;
        if (aNick.isEmpty() || aTag.isEmpty())
            return tr("Cada conta secundária precisa de Nick e Tag completos.");
        a["nick"] = aNick;
        a["tag"] = aTag;
        cleanAlts.append(a);
    }

    QVariantMap body;
    body["primary"] = cleanPrimary;
    body["altAccounts"] = cleanAlts;

    setLoading(true);
    backend()->saveAthleteAccounts(teamId.trimmed(), playerId.trimmed(), body);
    return {};
}

void AppController::deleteTeam(const QString &teamId) { setLoading(true); backend()->deleteTeam(teamId); }

void AppController::setActiveTeam(const QString &teamId)
{
    const bool changed = (teamId != m_activeTeamId);
    setActiveInternal(teamId);
    if (changed && m_authenticated)
        backend()->setActiveTeam(teamId);
}

void AppController::setActiveInternal(const QString &id)
{
    if (id == m_activeTeamId) return;
    m_activeTeamId = id;
    QSettings().setValue("session/activeTeamId", id);   // cache local entre execuções
    emit activeTeamChanging(id);
    emit activeTeamIdChanged();                         // RNF-L03: todas as áreas recarregam sem novo login
}

// --------------------------------------------------------------- Respostas --
void AppController::onResponse(IBackendService::Endpoint ep, const QVariantMap &p)
{
    using E = IBackendService::Endpoint;
    switch (ep) {
    case E::Login:
    case E::Register:
    case E::Me:
    case E::LinkAccount: {
        if (m_restoringSession) {
            m_restoringSession = false;
            emit restoringSessionChanged();
        }
        setLoading(false);
        setError({});
        m_profile = p.value("profile").toMap();
        emit profileChanged();
        m_needsLink = p.value("needsLink").toBool();
        emit needsAccountLinkChanged();
        if (ep == E::LinkAccount) emit toast(tr("Perfil atualizado."));
        if (!m_authenticated && !m_needsLink) {
            m_authenticated = true;
            emit authenticatedChanged();
            m_lcu->start();          // só inicia o monitor do cliente após autenticar
            refreshTeams();
        }
        break;
    }
    case E::Teams: {
        setLoading(false);
        m_teams = p.value("teams").toList();
        emit teamsChanged();
        // Servidor é a fonte da verdade para o time ativo; QSettings funciona apenas como cache/fallback.
        auto exists = [&](const QString &id) {
            if (id.isEmpty()) return false;
            for (const QVariant &t : m_teams)
                if (t.toMap().value("id").toString() == id) return true;
            return false;
        };
        QString wanted = p.value("activeTeamId").toString();
        if (!exists(wanted)) wanted = QSettings().value("session/activeTeamId").toString();
        if (!exists(wanted) && !m_teams.isEmpty()) wanted = m_teams.first().toMap().value("id").toString();
        if (m_teams.isEmpty()) wanted.clear();
        if (wanted == m_activeTeamId) emit activeTeamIdChanged(); // time pode ter sido editado
        else setActiveInternal(wanted);
        break;
    }
    case E::SaveTeam:   setLoading(false); emit toast(tr("Time salvo.")); refreshTeams(); break;
    case E::SaveAthleteAccounts:
        setLoading(false);
        emit toast(tr("Contas do atleta atualizadas e combinadas."));
        refreshTeams();
        break;
    case E::UploadLogo: emit toast(tr("Logo atualizado.")); refreshTeams(); break;
    case E::DeleteTeam: emit toast(tr("Time excluído.")); refreshTeams(); break;
    case E::ActiveTeam: break;
    case E::Logout:     break;
    case E::SyncHistory:
        emit toast(tr("Histórico sincronizado."));
        refreshTeams();
        break;
    default: break;
    }
}

void AppController::onFailure(IBackendService::Endpoint ep, const QString &message)
{
    using E = IBackendService::Endpoint;
    if (ep == E::Me && m_restoringSession) {
        m_restoringSession = false;
        emit restoringSessionChanged();
        setLoading(false);
        if (!message.isEmpty()) {
            setError(message);
            emit toast(message);
        }
        return;
    }
    if (ep == E::UploadLogo) {
        // Falha parcial: o time já foi salvo. Não desfaz; avisa e permite tentar de novo editando.
        const QString msg = tr("Time salvo, mas o logo não pôde ser enviado: %1").arg(message);
        setError(msg);
        emit toast(msg);
        refreshTeams();
        return;
    }
    if (ep == E::Login || ep == E::Register || ep == E::Me || ep == E::LinkAccount ||
        ep == E::Teams || ep == E::SaveTeam || ep == E::SaveAthleteAccounts ||
        ep == E::DeleteTeam || ep == E::ActiveTeam) {
        setLoading(false);
        setError(message);
        if (!message.isEmpty())
            emit toast(message);
    }
}
