#include "AgentProtocol.h"

#include <QJsonDocument>
#include <QJsonObject>

namespace AgentProtocol {

AgentMessage parseLine(const QByteArray &line)
{
    AgentMessage out;
    QJsonParseError err;
    const QJsonDocument doc = QJsonDocument::fromJson(line, &err);
    if (err.error != QJsonParseError::NoError || !doc.isObject())
        return out;

    const QJsonObject obj = doc.object();
    const QString type = obj.value(QStringLiteral("type")).toString();
    out.id = obj.value(QStringLiteral("id")).toString();

    if (type == QLatin1String("status")) {
        out.type = AgentMessage::Type::Status;
        out.text = obj.value(QStringLiteral("text")).toString();
    } else if (type == QLatin1String("progress")) {
        out.type = AgentMessage::Type::Progress;
        out.phase = obj.value(QStringLiteral("phase")).toString();
        out.text = obj.value(QStringLiteral("text")).toString();
    } else if (type == QLatin1String("reply")) {
        out.type = AgentMessage::Type::Reply;
        out.text = obj.value(QStringLiteral("text")).toString();
        const QJsonObject artifacts = obj.value(QStringLiteral("artifacts")).toObject();
        out.renderPath = artifacts.value(QStringLiteral("render")).toString();
        out.scenePath = artifacts.value(QStringLiteral("scene_json")).toString();
        const QJsonObject exports = artifacts.value(QStringLiteral("exports")).toObject();
        for (auto it = exports.constBegin(); it != exports.constEnd(); ++it)
            out.exportPaths << it.value().toString();
    } else if (type == QLatin1String("control")) {
        out.state = obj.value(QStringLiteral("state")).toString();
        if (!out.state.isEmpty())
            out.type = AgentMessage::Type::Control;
    } else if (type == QLatin1String("error")) {
        out.type = AgentMessage::Type::Error;
        out.text = obj.value(QStringLiteral("message")).toString();
    }
    return out;
}

} // namespace AgentProtocol
