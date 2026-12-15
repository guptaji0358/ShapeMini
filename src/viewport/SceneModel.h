#pragma once

#include <QObject>
#include <QVariantList>
#include <QString>
#include <QtQml/qqmlregistration.h>

// Loads the scene written by the Python agent (workspace/scene.json) into Qt Quick 3D
// geometry for the live viewport. Each entry of meshes() is a QVariantMap with
// "geometry" (QQuick3DGeometry*, world-space triangles, flat normals) and "color" ("#rrggbb").
// The whole scene is centred on the origin and scaled so its bounding sphere has radius 100,
// so the QML camera can use one fixed distance for any model.
class SceneModel : public QObject
{
    Q_OBJECT
    QML_ELEMENT
    Q_PROPERTY(QVariantList meshes READ meshes NOTIFY meshesChanged)

public:
    explicit SceneModel(QObject *parent = nullptr);

    QVariantList meshes() const;

    // Reads a local file path or file:// URL. Returns false (and emits loadFailed) on error.
    Q_INVOKABLE bool load(const QString &pathOrUrl);

signals:
    void meshesChanged();
    void loadFailed(const QString &message);

private:
    QVariantList m_meshes;
};
