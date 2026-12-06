// =============================================================================
//  AppLogger — registro persistente de logs (Qt/QML/HTTP) e crashes nativos
// =============================================================================
//  • Grava em %LOCALAPPDATA%\Lider\Lider Launcher\logs\lider.log (com rotacao).
//  • Captura avisos/erros do Qt e do motor QML via qInstallMessageHandler.
//  • No Windows, instala SetUnhandledExceptionFilter para registrar codigo de
//    excecao, modulo e stack trace em lider.log antes de o processo encerrar.
//  • Exposto ao QML como singleton `Logs` (import Lider.Core).
// =============================================================================
#pragma once

#include <QMutex>
#include <QObject>
#include <QString>
#include <QVariantList>

class AppLogger : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QVariantList entries READ entries NOTIFY entriesChanged)
    Q_PROPERTY(int errorCount READ errorCount NOTIFY entriesChanged)
    Q_PROPERTY(QString logFilePath READ logFilePath CONSTANT)
    Q_PROPERTY(QString logDirPath READ logDirPath CONSTANT)

public:
    explicit AppLogger(QObject *parent = nullptr);
    ~AppLogger() override;

    void install();

    QVariantList entries() const;
    int errorCount() const;
    QString logFilePath() const { return m_logFilePath; }
    QString logDirPath() const { return m_logDirPath; }

    Q_INVOKABLE void openLogFolder() const;
    Q_INVOKABLE void copyAll() const;
    Q_INVOKABLE void clear();

signals:
    void entriesChanged();

private:
    static void qtMessageHandler(QtMsgType type, const QMessageLogContext &ctx, const QString &msg);
    void appendEntry(const QString &level, const QString &category, const QString &message);
    static QString sanitize(QString text);

    mutable QMutex m_mutex;
    QString m_logDirPath;
    QString m_logFilePath;
    QVariantList m_entries;
    int m_errorCount = 0;
    bool m_installed = false;
};
