#include <QBuffer>
#include <QDir>
#include <QDirIterator>
#include <QFile>
#include <QImage>
#include <QMap>
#include <QQuick3DGeometry>
#include <QQuick3DTextureData>
#include <QTemporaryDir>
#include <QTest>

#include "viewport/SceneModel.h"
#include "viewport/SessionPlayback.h"

namespace {

QByteArray sceneJson(int meshes)
{
    QByteArrayList items;
    for (int i = 0; i < meshes; ++i)
        items.append(R"({"color":"#ff0000","positions":[0,0,0,1,0,0,0,1,0]})");
    return R"({"meshes":[)" + items.join(',') + "]}";
}

void writeFile(const QString &path, const QByteArray &data)
{
    QDir().mkpath(QFileInfo(path).path());
    QFile file(path);
    QVERIFY(file.open(QIODevice::WriteOnly));
    file.write(data);
}

QMap<QString, QByteArray> snapshot(const QString &root)
{
    QMap<QString, QByteArray> files;
    QDirIterator it(root, QDir::Files, QDirIterator::Subdirectories);
    while (it.hasNext()) {
        QFile file(it.next());
        if (file.open(QIODevice::ReadOnly))
            files.insert(file.fileName(), file.readAll());
    }
    return files;
}

} // namespace

class TestSessionPlayback : public QObject
{
    Q_OBJECT

    QScopedPointer<QTemporaryDir> m_dir;
    QScopedPointer<SceneModel> m_scene;
    QScopedPointer<SessionPlayback> m_playback;

    QString path(const QString &relative) const { return m_dir->filePath(relative); }

private slots:
    // Workspace with a live scene of 3 meshes and two sessions. The newer one has:
    // step 1 without artifacts, a damaged line, step 2 with 2 meshes, step 3 whose file is gone.
    void init()
    {
        m_dir.reset(new QTemporaryDir);
        QVERIFY(m_dir->isValid());
        writeFile(path("scene.json"), sceneJson(3));
        writeFile(path("sessions/20260101-000000/steps.jsonl"),
                  R"({"step":1,"request":"old","artifacts":{"scene_json":"x"}})" "\n");
        writeFile(path("sessions/20260101-000000/step-001/scene.json"), sceneJson(1));
        writeFile(path("sessions/20260202-000000/steps.jsonl"),
                  R"({"step":1,"request":"save","reply":"nothing","artifacts":{}})" "\n"
                  "{broken\n"
                  R"({"step":2,"request":"two cubes","artifacts":{"scene_json":"Z:\\elsewhere\\scene.json"}})" "\n"
                  R"({"step":3,"request":"gone","artifacts":{"scene_json":"x"}})" "\n");
        writeFile(path("sessions/20260202-000000/step-002/scene.json"), sceneJson(2));
        QDir().mkpath(path("sessions/not-a-session"));

        m_scene.reset(new SceneModel);
        m_playback.reset(new SessionPlayback);
        m_playback->setScene(m_scene.data());
        m_playback->setLiveScenePath(path("scene.json"));
        QVERIFY(m_scene->load(path("scene.json")));
    }

    void listsSessionsNewestFirst()
    {
        QCOMPARE(m_playback->sessions(), QStringList({"20260202-000000", "20260101-000000"}));
        QCOMPARE(m_playback->sessionId(), QString("20260202-000000"));
    }

    void listsStepsAndSkipsDamagedLines()
    {
        const QVariantList steps = m_playback->steps();
        QCOMPARE(steps.size(), 3);
        QCOMPARE(steps.at(0).toMap().value("request").toString(), QString("save"));
        QVERIFY(!steps.at(0).toMap().value("hasScene").toBool());
        QVERIFY(steps.at(1).toMap().value("hasScene").toBool());
        QVERIFY(!steps.at(2).toMap().value("hasScene").toBool());
    }

    void showsRecordedStepAndReturns()
    {
        QVERIFY(m_playback->showStep(2));
        QVERIFY(m_playback->active());
        QCOMPARE(m_playback->activeStep(), 2);
        QCOMPARE(m_scene->meshes().size(), 2);
        m_playback->showLive();
        QVERIFY(!m_playback->active());
        QCOMPARE(m_scene->meshes().size(), 3);
    }

    void stepWithoutSceneLeavesViewUnchanged()
    {
        QVERIFY(!m_playback->showStep(1));
        QVERIFY(!m_playback->showStep(3));
        QVERIFY(!m_playback->showStep(99));
        QVERIFY(!m_playback->active());
        QVERIFY(!m_playback->error().isEmpty());
        QCOMPARE(m_scene->meshes().size(), 3);
    }

    void unreadableSceneLeavesViewUnchanged()
    {
        writeFile(path("sessions/20260202-000000/step-002/scene.json"), "not json");
        QVERIFY(!m_playback->showStep(2));
        QVERIFY(!m_playback->active());
        QCOMPARE(m_scene->meshes().size(), 3);
    }

    void returningWithoutLiveSceneEmptiesView()
    {
        QVERIFY(QFile::remove(path("scene.json")));
        QVERIFY(m_playback->showStep(2));
        m_playback->showLive();
        QVERIFY(m_scene->meshes().isEmpty());
        QVERIFY(!QFile::exists(path("scene.json")));
    }

    void newLiveSceneEndsPlayback()
    {
        QVERIFY(m_playback->showStep(2));
        writeFile(path("scene.json"), sceneJson(4));
        m_playback->showLiveScene(path("scene.json"));
        QVERIFY(!m_playback->active());
        QCOMPARE(m_scene->meshes().size(), 4);
    }

    void selectsAnotherSession()
    {
        m_playback->setSessionId("20260101-000000");
        QCOMPARE(m_playback->steps().size(), 1);
        QVERIFY(m_playback->showStep(1));
        QCOMPARE(m_playback->activeSession(), QString("20260101-000000"));
        QCOMPARE(m_scene->meshes().size(), 1);
    }

    void rejectsUnknownSessionId()
    {
        m_playback->setSessionId("../..");
        QCOMPARE(m_playback->sessionId(), QString("20260202-000000"));
    }

    void refreshPicksUpNewSteps()
    {
        QFile file(path("sessions/20260202-000000/steps.jsonl"));
        QVERIFY(file.open(QIODevice::Append));
        file.write(R"({"step":4,"request":"later","artifacts":{"scene_json":"x"}})" "\n");
        file.close();
        writeFile(path("sessions/20260202-000000/step-004/scene.json"), sceneJson(1));
        m_playback->refresh();
        QCOMPARE(m_playback->steps().size(), 4);
        QVERIFY(m_playback->steps().at(3).toMap().value("hasScene").toBool());
    }

    void exposesRecordedPhases()
    {
        writeFile(path("sessions/20260202-000000/steps.jsonl"),
                  R"json({"step":1,"request":"cube","phases":[{"phase":"ACT","text":"Create 1 cube(s)"},{"text":"no name"},7,{"phase":"VERIFY","text":"Checking"}]})json" "\n"
                  R"({"step":2,"request":"old format"})" "\n");
        m_playback->refresh();
        const QVariantList phases = m_playback->steps().at(0).toMap().value("phases").toList();
        QCOMPARE(phases.size(), 2);
        QCOMPARE(phases.at(0).toMap().value("phase").toString(), QString("ACT"));
        QCOMPARE(phases.at(0).toMap().value("text").toString(), QString("Create 1 cube(s)"));
        QCOMPARE(phases.at(1).toMap().value("phase").toString(), QString("VERIFY"));
        QVERIFY(m_playback->steps().at(1).toMap().value("phases").toList().isEmpty());
    }

    void exposesScreenshotFromStepFolder()
    {
        // The recorded folder no longer matters: only the file name is looked up in step-NNN/.
        writeFile(path("sessions/20260202-000000/steps.jsonl"),
                  R"({"step":1,"request":"cube","artifacts":{"render":"Z:\\moved\\preview a.png"}})" "\n"
                  R"({"step":2,"request":"missing","artifacts":{"render":"Z:\\moved\\gone.png"}})" "\n"
                  R"({"step":3,"request":"no render","artifacts":{}})" "\n");
        writeFile(path("sessions/20260202-000000/step-001/preview a.png"), "png");
        m_playback->refresh();
        const QVariantList steps = m_playback->steps();
        QCOMPARE(QUrl(steps.at(0).toMap().value("screenshot").toString()).toLocalFile(),
                 QFileInfo(path("sessions/20260202-000000/step-001/preview a.png")).absoluteFilePath());
        QVERIFY(steps.at(1).toMap().value("screenshot").toString().isEmpty());
        QVERIFY(steps.at(2).toMap().value("screenshot").toString().isEmpty());
    }

    void screenshotNeverLeavesStepFolder()
    {
        writeFile(path("outside.png"), "png");
        writeFile(path("sessions/20260202-000000/steps.jsonl"),
                  R"({"step":2,"request":"escape","artifacts":{"render":"../../../outside.png"}})" "\n"
                  R"({"step":3,"request":"dots","artifacts":{"render":".."}})" "\n");
        m_playback->refresh();
        for (const QVariant &step : m_playback->steps())
            QVERIFY(step.toMap().value("screenshot").toString().isEmpty());
    }

    void texturedMeshGetsUvsAndTexture()
    {
        QImage image(2, 2, QImage::Format_RGBA8888);
        image.fill(Qt::red);
        image.setPixelColor(0, 1, Qt::blue); // bottom-left pixel of the file
        QByteArray png;
        QBuffer buffer(&png);
        QVERIFY(buffer.open(QIODevice::WriteOnly));
        QVERIFY(image.save(&buffer, "PNG"));
        const QString file = path("textured.json");
        writeFile(file, QByteArray("{\"textures\":[\"PNG\"],\"meshes\":[{\"color\":\"#ff0000\",\"positions\":[0,0,0,1,0,0,0,1,0],\"uvs\":[0,0,1,0,0,1],\"texture\":0},{\"color\":\"#00ff00\",\"positions\":[0,0,1,1,0,1,0,1,1]}]}").replace("PNG", png.toBase64()));
        QVERIFY(m_scene->load(file));
        QCOMPARE(m_scene->meshes().size(), 2);

        const QVariantMap textured = m_scene->meshes().at(0).toMap();
        auto *texture = qobject_cast<QQuick3DTextureData *>(textured.value("texture").value<QObject *>());
        QVERIFY(texture);
        QCOMPARE(texture->size(), QSize(2, 2));
        // Flipped on load: UV (0,0) is bottom-left, so the blue pixel is in the first row.
        QCOMPARE(texture->textureData().left(4), QByteArray::fromHex("0000ffff"));
        auto *geometry = qobject_cast<QQuick3DGeometry *>(textured.value("geometry").value<QObject *>());
        QVERIFY(geometry);
        QCOMPARE(geometry->stride(), 8 * int(sizeof(float)));

        const QVariantMap plain = m_scene->meshes().at(1).toMap();
        QVERIFY(!plain.value("texture").value<QObject *>());
        QCOMPARE(qobject_cast<QQuick3DGeometry *>(plain.value("geometry").value<QObject *>())->stride(),
                 6 * int(sizeof(float)));
    }

    void badTextureDataFallsBackToColour()
    {
        const QString file = path("bad-texture.json");
        writeFile(file, QByteArray("{\"textures\":[\"bm90IGFuIGltYWdl\"],\"meshes\":[{\"color\":\"#ff0000\",\"positions\":[0,0,0,1,0,0,0,1,0],\"uvs\":[0,0,1,0,0,1],\"texture\":0},{\"color\":\"#ff0000\",\"positions\":[0,0,0,1,0,0,0,1,0],\"uvs\":[0,0],\"texture\":7}]}"));
        QVERIFY(m_scene->load(file));
        QCOMPARE(m_scene->meshes().size(), 2);
        for (const QVariant &mesh : m_scene->meshes())
            QVERIFY(!mesh.toMap().value("texture").value<QObject *>());
    }

    void newSessionBecomesSelected()
    {
        m_playback->setSessionId("20260101-000000");
        m_playback->refresh();
        QCOMPARE(m_playback->sessionId(), QString("20260101-000000"));
        writeFile(path("sessions/20260303-000000/steps.jsonl"),
                  R"({"step":1,"request":"new run"})" "\n");
        m_playback->refresh();
        QCOMPARE(m_playback->sessionId(), QString("20260303-000000"));
        QCOMPARE(m_playback->steps().size(), 1);
    }

    void noSessionsFolder()
    {
        QTemporaryDir empty;
        m_playback->setLiveScenePath(empty.filePath("scene.json"));
        QVERIFY(m_playback->sessions().isEmpty());
        QVERIFY(m_playback->steps().isEmpty());
        QVERIFY(m_playback->sessionId().isEmpty());
    }

    void playbackChangesNoFiles()
    {
        const auto before = snapshot(m_dir->path());
        m_playback->refresh();
        QVERIFY(m_playback->showStep(2));
        m_playback->setSessionId("20260101-000000");
        QVERIFY(m_playback->showStep(1));
        m_playback->showLive();
        QCOMPARE(snapshot(m_dir->path()), before);
    }
};

QTEST_MAIN(TestSessionPlayback)
#include "tst_sessionplayback.moc"
