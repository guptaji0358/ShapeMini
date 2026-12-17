#include "viewport/SceneModel.h"

#include <QFile>
#include <QQuick3DGeometry>
#include <QTemporaryDir>
#include <QTest>

// Animation frames in scene.json: detection, playback state and the vertex data shown per frame.
class TestSceneAnimation : public QObject
{
    Q_OBJECT

private slots:
    void stillSceneIsNotAnimated()
    {
        SceneModel model;
        QVERIFY(model.load(write(R"({"meshes":[{"positions":[0,0,0, 1,0,0, 0,1,0]}]})")));
        QVERIFY(!model.animated());
        QVERIFY(!model.playing());
        model.setPlaying(true);
        QVERIFY(!model.playing());
    }

    void framesReplaceTheVertexDataAndLoop()
    {
        SceneModel model;
        QVERIFY(model.load(write(R"({"fps":12,"meshes":[{"positions":[0,0,0, 1,0,0, 0,1,0],
            "frames":[[0,0,0, 1,0,0, 0,1,0], [0,0,0, 1,0,0, 0,0,1]]}]})")));
        QVERIFY(model.animated());
        QVERIFY(model.playing());
        model.setPlaying(false); // step by hand below

        auto *geometry = qobject_cast<QQuick3DGeometry *>(
            model.meshes().first().toMap().value("geometry").value<QObject *>());
        QVERIFY(geometry);
        const QByteArray first = geometry->vertexData();
        const int attributes = geometry->attributeCount();
        model.advanceFrame();
        QVERIFY(geometry->vertexData() != first);
        QCOMPARE(geometry->vertexData().size(), first.size());
        QCOMPARE(geometry->attributeCount(), attributes);
        model.advanceFrame();
        QCOMPARE(geometry->vertexData(), first);
    }

    void framesOfTheWrongLengthAreIgnored()
    {
        SceneModel model;
        QVERIFY(model.load(write(R"({"fps":12,"meshes":[{"positions":[0,0,0, 1,0,0, 0,1,0],
            "frames":[[0,0,0], [1,1,1]]}]})")));
        QVERIFY(!model.animated());
    }

    void clearStopsPlayback()
    {
        SceneModel model;
        QVERIFY(model.load(write(R"({"fps":12,"meshes":[{"positions":[0,0,0, 1,0,0, 0,1,0],
            "frames":[[0,0,0, 1,0,0, 0,1,0], [0,0,0, 1,0,0, 0,0,1]]}]})")));
        model.clear();
        QVERIFY(!model.animated());
        QVERIFY(!model.playing());
    }

private:
    QString write(const QByteArray &json)
    {
        const QString path = m_dir.filePath(QStringLiteral("scene.json"));
        QFile file(path);
        if (file.open(QIODevice::WriteOnly | QIODevice::Truncate))
            file.write(json);
        return path;
    }

    QTemporaryDir m_dir;
};

QTEST_GUILESS_MAIN(TestSceneAnimation)
#include "tst_sceneanimation.moc"
