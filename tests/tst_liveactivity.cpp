#include <QSignalSpy>
#include <QTest>

#include "core/LiveActivity.h"

class TestLiveActivity : public QObject
{
    Q_OBJECT

private slots:
    void tracksPhasesOfARequest()
    {
        LiveActivity live;
        live.begin("1", "make a cube");
        live.addPhase("1", "OBSERVE", "Reading the scene");
        live.addPhase("1", "ACT", "Create 1 cube(s)");
        QCOMPARE(live.runs().size(), 1);
        const QVariantMap run = live.runs().at(0).toMap();
        QCOMPARE(run.value("request").toString(), QString("make a cube"));
        const QVariantList phases = run.value("phases").toList();
        QCOMPARE(phases.size(), 2);
        QCOMPARE(phases.at(1).toMap().value("text").toString(), QString("Create 1 cube(s)"));
    }

    void queuedRequestsStaySeparate()
    {
        LiveActivity live;
        live.begin("1", "first");
        live.begin("2", "second");
        live.addPhase("2", "PLAN", "p");
        QVERIFY(live.runs().at(0).toMap().value("phases").toList().isEmpty());
        live.finish("1");
        QCOMPARE(live.runs().size(), 1);
        QCOMPARE(live.runs().at(0).toMap().value("id").toString(), QString("2"));
    }

    void ignoresFailedSendsDuplicatesAndUnknownIds()
    {
        LiveActivity live;
        QSignalSpy spy(&live, &LiveActivity::runsChanged);
        live.begin("", "agent offline");
        live.addPhase("9", "ACT", "x");
        live.finish("9");
        live.clear();
        QCOMPARE(spy.count(), 0);
        live.begin("1", "once");
        live.begin("1", "twice");
        live.addPhase("1", "", "no phase name");
        QCOMPARE(spy.count(), 1);
    }

    void clearDropsEverything()
    {
        LiveActivity live;
        live.begin("1", "a");
        live.begin("2", "b");
        live.clear();
        QVERIFY(live.runs().isEmpty());
    }
};

QTEST_MAIN(TestLiveActivity)
#include "tst_liveactivity.moc"
