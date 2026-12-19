#pragma once

#include <QObject>
#include <QProcess>
#include <QString>
#include <QtQml/qqmlregistration.h>

// Boundary between the C++ core and the Python agent runtime.
// Protocol: one JSON object per line over the child's stdin/stdout.
// Requests:  {"id":"<n>","type":"chat","text":"..."}
// Responses: {"type":"progress","id","phase","text"} | {"id","type":"reply","text","artifacts"} |
//            {"type":"status",...} | {"type":"error",...}
// See docs/ipc-protocol.md for the full contract.
class AgentBridge : public QObject
{
    Q_OBJECT
    QML_ELEMENT
    Q_PROPERTY(bool running READ running NOTIFY runningChanged)
    Q_PROPERTY(QString lastStatus READ lastStatus NOTIFY lastStatusChanged)
    // State of the agent's task control: idle, running, pausing, paused, interrupting, manual.
    Q_PROPERTY(QString taskState READ taskState NOTIFY taskStateChanged)

public:
    explicit AgentBridge(QObject *parent = nullptr);
    ~AgentBridge() override;

    bool running() const;
    QString lastStatus() const;
    QString taskState() const { return m_taskState; }
    // action: pause, resume, interrupt, takeover, handback (or status, to subscribe to state messages).
    Q_INVOKABLE void sendControl(const QString &action);

    // Starts the Python agent runtime. pythonExe defaults to "python".
    Q_INVOKABLE bool start(const QString &pythonExe = QStringLiteral("python"));
    Q_INVOKABLE void stop();
    Q_INVOKABLE QString sendChat(const QString &text);
    // Path of the live-view scene file (workspace/scene.json), same folder rule as the Python agent.
    Q_INVOKABLE QString workspaceScenePath() const;
    // False only if workspace/settings.json sets "keep_models_on_close": false. Default true.
    Q_INVOKABLE bool keepModelsOnClose() const;
    // Deletes the working scene (scene.json, scene.blend). Exports and previews are kept.
    Q_INVOKABLE void clearLiveScene();

signals:
    void runningChanged();
    void lastStatusChanged();
    void taskStateChanged();
    void progressReceived(const QString &requestId, const QString &phase, const QString &text);
    void replyReceived(const QString &requestId, const QString &text);
    // Emitted for a reply that has a PNG preview. url is a file:// URL the viewport can show.
    void renderReady(const QString &url);
    void exportsReady(const QStringList &paths);
    // Emitted for a reply that carries live 3D view data (scene.json). path is a local file path.
    void sceneReady(const QString &path);
    void errorReceived(const QString &message);

private:
    void onReadyRead();
    void handleLine(const QByteArray &line);
    void setTaskState(const QString &state);

    QString m_taskState = QStringLiteral("idle");

    QProcess m_process;
    QByteArray m_buffer;
    quint64 m_nextId = 1;
    QString m_lastStatus;
};
