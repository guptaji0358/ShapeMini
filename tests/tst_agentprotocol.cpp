#include <QtTest/QtTest>

#include "core/AgentProtocol.h"

class TstAgentProtocol : public QObject
{
    Q_OBJECT

private slots:
    void parsesStatus()
    {
        const auto m = AgentProtocol::parseLine(R"({"type":"status","text":"runtime 0.2.0 ready"})");
        QCOMPARE(m.type, AgentMessage::Type::Status);
        QCOMPARE(m.text, QStringLiteral("runtime 0.2.0 ready"));
    }

    void parsesProgressWithPhase()
    {
        const auto m = AgentProtocol::parseLine(R"({"type":"progress","id":"4","phase":"ACT","text":"Create 1 cube"})");
        QCOMPARE(m.type, AgentMessage::Type::Progress);
        QCOMPARE(m.id, QStringLiteral("4"));
        QCOMPARE(m.phase, QStringLiteral("ACT"));
        QCOMPARE(m.text, QStringLiteral("Create 1 cube"));
    }

    void parsesReplyWithArtifacts()
    {
        const auto m = AgentProtocol::parseLine(
            R"({"type":"reply","id":"4","text":"Done","artifacts":{"render":"C:/x/p.png","exports":{"glb":"C:/x/model.glb","obj":"C:/x/model.obj"}}})");
        QCOMPARE(m.type, AgentMessage::Type::Reply);
        QCOMPARE(m.id, QStringLiteral("4"));
        QCOMPARE(m.renderPath, QStringLiteral("C:/x/p.png"));
        QCOMPARE(m.exportPaths.size(), 2);
        QVERIFY(m.exportPaths.contains(QStringLiteral("C:/x/model.glb")));
    }

    void replyWithoutArtifactsHasNoPaths()
    {
        const auto m = AgentProtocol::parseLine(R"({"type":"reply","id":"1","text":"hi"})");
        QCOMPARE(m.type, AgentMessage::Type::Reply);
        QVERIFY(m.renderPath.isEmpty());
        QVERIFY(m.exportPaths.isEmpty());
    }

    void parsesError()
    {
        const auto m = AgentProtocol::parseLine(R"({"type":"error","message":"bad json"})");
        QCOMPARE(m.type, AgentMessage::Type::Error);
        QCOMPARE(m.text, QStringLiteral("bad json"));
    }

    void parsesControlState()
    {
        const auto m = AgentProtocol::parseLine(R"({"type":"control","state":"paused"})");
        QCOMPARE(m.type, AgentMessage::Type::Control);
        QCOMPARE(m.state, QStringLiteral("paused"));
        QCOMPARE(AgentProtocol::parseLine(R"({"type":"control"})").type, AgentMessage::Type::Unknown);
    }

    void malformedLinesAreUnknown()
    {
        QCOMPARE(AgentProtocol::parseLine("not json").type, AgentMessage::Type::Unknown);
        QCOMPARE(AgentProtocol::parseLine("[1,2]").type, AgentMessage::Type::Unknown);
        QCOMPARE(AgentProtocol::parseLine(R"({"type":"mystery"})").type, AgentMessage::Type::Unknown);
    }
};

QTEST_APPLESS_MAIN(TstAgentProtocol)
#include "tst_agentprotocol.moc"
