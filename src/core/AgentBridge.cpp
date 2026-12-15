#include "AgentBridge.h"

#include <QCoreApplication>
#include <QDir>
#include <QJsonDocument>
#include <QJsonObject>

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

bool AgentBridge::start(const QString &pythonExe)
{
    if (running())
        return true;

    // Run the agent package from the python/ folder next to the executable.
    // -I = isolated mode: ignore environment and user site, so no shadowing modules.
    const QString workDir = QCoreApplication::applicationDirPath() + QStringLiteral("/../python");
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
    QJsonParseError err;
    const QJsonDocument doc = QJsonDocument::fromJson(line, &err);
    if (err.error != QJsonParseError::NoError || !doc.isObject()) {
        emit errorReceived(QStringLiteral("Malformed agent message: ") + QString::fromUtf8(line));
        return;
    }
    const QJsonObject obj = doc.object();
    const QString type = obj.value(QStringLiteral("type")).toString();

    if (type == QLatin1String("reply")) {
        emit replyReceived(obj.value(QStringLiteral("id")).toString(),
                           obj.value(QStringLiteral("text")).toString());
    } else if (type == QLatin1String("status")) {
        m_lastStatus = obj.value(QStringLiteral("text")).toString();
        emit lastStatusChanged();
    } else if (type == QLatin1String("error")) {
        emit errorReceived(obj.value(QStringLiteral("message")).toString());
    }
}
