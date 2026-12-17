#pragma once

#include <QObject>
#include <QVariantList>
#include <QString>
#include <QTimer>
#include <QVector3D>
#include <QtQml/qqmlregistration.h>

class QQuick3DGeometry;

// Loads the scene written by the Python agent (workspace/scene.json) into Qt Quick 3D
// geometry for the live viewport. Each entry of meshes() is a QVariantMap with
// "geometry" (QQuick3DGeometry*, world-space triangles, flat normals), "color" ("#rrggbb") and
// "texture" (QQuick3DTextureData* with the base colour image, or a null object when untextured).
// The whole scene is centred on the origin and scaled so its bounding sphere has radius 100,
// so the QML camera can use one fixed distance for any model.
class SceneModel : public QObject
{
    Q_OBJECT
    QML_ELEMENT
    Q_PROPERTY(QVariantList meshes READ meshes NOTIFY meshesChanged)
    // True when the loaded scene has sampled animation frames ("frames" and "fps" in scene.json).
    Q_PROPERTY(bool animated READ animated NOTIFY meshesChanged)
    Q_PROPERTY(bool playing READ playing WRITE setPlaying NOTIFY playingChanged)

public:
    explicit SceneModel(QObject *parent = nullptr);

    QVariantList meshes() const;
    bool animated() const { return !m_animations.isEmpty(); }
    bool playing() const { return m_timer.isActive(); }
    void setPlaying(bool playing);
    // Shows the next sampled frame, wrapping around. The playback timer calls this.
    Q_INVOKABLE void advanceFrame();

    // Reads a local file path or file:// URL. Returns false (and emits loadFailed) on error.
    Q_INVOKABLE bool load(const QString &pathOrUrl);
    // Empties the view. Does not touch any file.
    Q_INVOKABLE void clear();

signals:
    void meshesChanged();
    void loadFailed(const QString &message);
    void playingChanged();

private:
    void releaseMeshes();

    struct Animation
    {
        QQuick3DGeometry *geometry; // owned through m_meshes
        QVector<QVector<float>> frames;
        QVector<float> uvs;
        QVector3D lo, hi;
    };
    QList<Animation> m_animations;
    QTimer m_timer;
    int m_frame = 0;

    QVariantList m_meshes;
    QList<QObject *> m_textures; // shared between mesh entries
};
