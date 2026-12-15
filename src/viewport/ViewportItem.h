#pragma once

#include <QQuickPaintedItem>
#include <QtQml/qqmlregistration.h>

// Custom 3D viewport host. Milestone M2 placeholder: draws a perspective-free
// ground grid and axis gizmo with QPainter. The real renderer (fed by Blender
// output or exported geometry) replaces paint() later without changing the QML API.
class ViewportItem : public QQuickPaintedItem
{
    Q_OBJECT
    QML_ELEMENT

public:
    explicit ViewportItem(QQuickItem *parent = nullptr);

    void paint(QPainter *painter) override;
};
