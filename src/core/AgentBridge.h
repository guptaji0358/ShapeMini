#pragma once

#include <QObject>
#include <QProcess>
#include <QString>
#include <QtQml/qqmlregistration.h>

// Boundary between the C++ core and the Python agent runtime.
// Protocol: one JSON object per line over the child's stdin/stdout.
// Requests:  {"id":"<n>","type":"chat","text":"..."}
// Responses: {"id":"<n>","type":"reply","text":"..."} | {"type":"status",...} | {"type":"error",...}
// See docs/ipc-protocol.md for the full contract.
class AgentBridge : public QObject
{
    Q_OBJECT
    QML_ELEMENT
    Q_PROPERTY(bool running READ running NOTIFY runningChanged)
    Q_PROPERTY(QString lastStatus READ lastStatus NOTIFY lastStatusChanged)

public:
    explicit AgentBridge(QObject *parent = nullptr);
    ~AgentBridge() override;

    bool running() const;
    QString lastStatus() const;

    // Starts the Python agent runtime. pythonExe defaults to "python".
    Q_INVOKABLE bool start(const QString &pythonExe = QStringLiteral("python"));
    Q_INVOKABLE void stop();
    Q_INVOKABLE QString sendChat(const QString &text);

signals:
    void runningChanged();
    void lastStatusChanged();
    void replyReceived(const QString &requestId, const QString &text);
    void errorReceived(const QString &message);

private:
    void onReadyRead();
    void handleLine(const QByteArray &line);

    QProcess m_process;
    QByteArray m_buffer;
    quint64 m_nextId = 1;
    QString m_lastStatus;
};
