#include <QGuiApplication>
#include <QProcessEnvironment>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QQuickStyle>
#include <QUrl>

#include "core/AgentBridge.h"
#include "core/BlenderBackend.h"

int main(int argc, char *argv[])
{
    QGuiApplication app(argc, argv);
    app.setOrganizationName(QStringLiteral("AI3DStudio"));
    app.setApplicationName(QStringLiteral("AI 3D Studio"));

    // Style is set explicitly so the custom dark shell does not depend on the OS theme.
    QQuickStyle::setStyle(QStringLiteral("Basic"));

    // Python interpreter for the agent runtime: AI3D_PYTHON, else "python" on PATH.
    const QString envPython = QProcessEnvironment::systemEnvironment().value(QStringLiteral("AI3D_PYTHON")).trimmed();
    const QString pythonInterpreter = envPython.isEmpty() ? QStringLiteral("python") : envPython;

    QQmlApplicationEngine engine;
    engine.rootContext()->setContextProperty(QStringLiteral("pythonInterpreter"), pythonInterpreter);
    QObject::connect(
        &engine, &QQmlApplicationEngine::objectCreationFailed,
        &app, [] { QCoreApplication::exit(-1); }, Qt::QueuedConnection);

    engine.loadFromModule(QStringLiteral("AI3DStudio"), QStringLiteral("Main"));
    if (engine.rootObjects().isEmpty())
        return -1;

    return app.exec();
}
