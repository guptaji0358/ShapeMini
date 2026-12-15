#include "AgentBridge.h"

#include <QCoreApplication>
#include <QDir>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QUrl>

#include "AgentProtocol.h"

AgentBridge::AgentBridge(QObject *parent)
    : QObject(parent)
{
    connect(&m_process, &QProcess::readyReadStandardOutput, this, &AgentBridge::onReadyRead);
    connect(&m_process, &QProcess::stateChanged, this, [this] { emit runningChanged(); });
    connect(&m_process, &QProcess::errorOccurred, this, [this](QProcess::ProcessError) {
        emit errorReceived(m_process.errorString());
    });
}

AgentBridge::~AgentBridge()
{
    stop();
}

bool AgentBridge::running() const
{
    return m_process.state() != QProcess::NotRunning;
}

QString AgentBridge::lastStatus() const
{
    return m_lastStatus;
}

static QString findPythonDir()
{
    QDir dir(QCoreApplication::applicationDirPath());
    for (int depth = 0; depth < 6; ++depth) {
        if (QFileInfo::exists(dir.filePath(QStringLiteral("python/studio_agent/__init__.py"))))
            return dir.filePath(QStringLiteral("python"));
        if (!dir.cdUp())
            break;
    }
    return QDir(QCoreApplication::applicationDirPath() + QStringLiteral("/../python")).absolutePath();
}

QString AgentBridge::workspaceScenePath() const
{
    // AI3D_WORKSPACE if set (same rule as blender_runner.default_workspace), else <repo>/workspace.
    const QString env = qEnvironmentVariable("AI3D_WORKSPACE").trimmed();
    const QString workspace = env.isEmpty() ? QDir::cleanPath(findPythonDir() + QStringLiteral("/../workspace")) : env;
    return QDir(workspace).filePath(QStringLiteral("scene.json"));
}

bool AgentBridge::start(const QString &pythonExe)
{
    if (running())
        return true;

    // Run the agent package from the python/ folder: next to the executable (installed layout,
    // bin/../python) or in an ancestor folder (build tree, build/src/../../python).
    // -I = isolated mode: ignore environment and user site, so no shadowing modules.
    const QString workDir = findPythonDir();
    m_process.setWorkingDirectory(workDir);
    m_process.setProgram(pythonExe);
    // -I ignores the working directory on sys.path, so the bootstrap adds the python/
    // folder explicitly (passed as argv[1]) before running the package as __main__.
    const QString pythonDir = QDir(workDir).absolutePath();
    const QString bootstrap = QStringLiteral(
        "import sys, runpy; sys.path.insert(0, sys.argv[1]); "
        "runpy.run_module('studio_agent', run_name='__main__', alter_sys=True)");
    m_process.setArguments({QStringLiteral("-I"), QStringLiteral("-c"), bootstrap, pythonDir});
    m_process.start();
    return m_process.waitForStarted(5000);
}

void AgentBridge::stop()
{
    if (!running())
        return;
    m_process.closeWriteChannel();
    if (!m_process.waitForFinished(2000)) {
        m_process.kill();
        m_process.waitForFinished(2000);
    }
}

QString AgentBridge::sendChat(const QString &text)
{
    const QString id = QString::number(m_nextId++);
    QJsonObject msg{{QStringLiteral("id"), id},
                    {QStringLiteral("type"), QStringLiteral("chat")},
                    {QStringLiteral("text"), text}};
    QByteArray line = QJsonDocument(msg).toJson(QJsonDocument::Compact) + '\n';
    if (!running()) {
        emit errorReceived(QStringLiteral("Agent runtime is not running."));
        return {};
    }
    m_process.write(line);
    return id;
}

void AgentBridge::onReadyRead()
{
    m_buffer += m_process.readAllStandardOutput();
    int idx;
    while ((idx = m_buffer.indexOf('\n')) != -1) {
        const QByteArray line = m_buffer.left(idx).trimmed();
        m_buffer.remove(0, idx + 1);
        if (!line.isEmpty())
            handleLine(line);
    }
}

void AgentBridge::handleLine(const QByteArray &line)
{
    const AgentMessage msg = AgentProtocol::parseLine(line);
    switch (msg.type) {
    case AgentMessage::Type::Status:
        m_lastStatus = msg.text;
        emit lastStatusChanged();
        break;
    case AgentMessage::Type::Progress:
        m_lastStatus = msg.phase + QStringLiteral(": ") + msg.text;
        emit lastStatusChanged();
        emit progressReceived(msg.id, msg.phase, msg.text);
        break;
    case AgentMessage::Type::Reply:
        emit replyReceived(msg.id, msg.text);
        if (!msg.scenePath.isEmpty())
            emit sceneReady(msg.scenePath);
        if (!msg.renderPath.isEmpty())
            emit renderReady(QUrl::fromLocalFile(msg.renderPath).toString());
        if (!msg.exportPaths.isEmpty())
            emit exportsReady(msg.exportPaths);
        break;
    case AgentMessage::Type::Error:
        emit errorReceived(msg.text);
        break;
    case AgentMessage::Type::Unknown:
        emit errorReceived(QStringLiteral("Malformed agent message: ") + QString::fromUtf8(line));
        break;
    }
}
