#pragma once

#include <QByteArray>
#include <QString>
#include <QStringList>

// One line of the Python agent's JSON-lines output (docs/ipc-protocol.md, protocol v0.2).
// Pure parsing with no process or Qt Quick dependency, so it is unit-tested directly.
struct AgentMessage
{
    enum class Type { Unknown, Status, Progress, Reply, Error, Control };

    Type type = Type::Unknown;
    QString id;               // request id (progress, reply; error when given)
    QString text;             // status text, progress text, reply text, or error message
    QString state;            // control only: idle, running, pausing, paused, interrupting, manual
    QString phase;            // progress only: OBSERVE, REASON, PLAN, ACT, VERIFY, ITERATE
    QString renderPath;       // reply artifacts.render (PNG preview), empty if none
    QStringList exportPaths;  // reply artifacts.exports values, empty if none
    QString scenePath;        // reply artifacts.scene_json (live 3D view data), empty if none
};

namespace AgentProtocol {
// Returns Type::Unknown for malformed JSON, non-objects, or unknown message types.
AgentMessage parseLine(const QByteArray &line);
}
