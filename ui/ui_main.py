# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'main.ui'
##
## Created by: Qt User Interface Compiler version 6.10.2
##
## WARNING! All changes made in this file will be lost when recompiling UI file!
################################################################################

from PySide6.QtCore import (QCoreApplication, QDate, QDateTime, QLocale,
    QMetaObject, QObject, QPoint, QRect,
    QSize, QTime, QUrl, Qt)
from PySide6.QtGui import (QBrush, QColor, QConicalGradient, QCursor,
    QFont, QFontDatabase, QGradient, QIcon,
    QImage, QKeySequence, QLinearGradient, QPainter,
    QPalette, QPixmap, QRadialGradient, QTransform)
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QPushButton, QSizePolicy,
    QSpacerItem, QVBoxLayout, QWidget)

class Ui_CaptureView(object):
    def setupUi(self, CaptureView):
        if not CaptureView.objectName():
            CaptureView.setObjectName(u"CaptureView")
        self.rootLayout = QVBoxLayout(CaptureView)
        self.rootLayout.setSpacing(12)
        self.rootLayout.setObjectName(u"rootLayout")
        self.rootLayout.setContentsMargins(22, 17, 22, 12)
        self.headerLayout = QHBoxLayout()
        self.headerLayout.setSpacing(14)
        self.headerLayout.setObjectName(u"headerLayout")
        self.titleLayout = QVBoxLayout()
        self.titleLayout.setSpacing(4)
        self.titleLayout.setObjectName(u"titleLayout")
        self.pageTitle = QLabel(CaptureView)
        self.pageTitle.setObjectName(u"pageTitle")
        self.pageTitle.setProperty(u"role", u"title")

        self.titleLayout.addWidget(self.pageTitle)

        self.deviceDetail = QLabel(CaptureView)
        self.deviceDetail.setObjectName(u"deviceDetail")
        self.deviceDetail.setProperty(u"role", u"muted")
        self.deviceDetail.setTextFormat(Qt.PlainText)

        self.titleLayout.addWidget(self.deviceDetail)


        self.headerLayout.addLayout(self.titleLayout)

        self.headerSpace = QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.headerLayout.addItem(self.headerSpace)

        self.connectionBadge = QLabel(CaptureView)
        self.connectionBadge.setObjectName(u"connectionBadge")
        self.connectionBadge.setAlignment(Qt.AlignCenter)

        self.headerLayout.addWidget(self.connectionBadge, 0, Qt.AlignVCenter)


        self.rootLayout.addLayout(self.headerLayout)

        self.controlPanel = QFrame(CaptureView)
        self.controlPanel.setObjectName(u"controlPanel")
        self.controlPanel.setProperty(u"role", u"panel")
        self.controlsLayout = QHBoxLayout(self.controlPanel)
        self.controlsLayout.setSpacing(10)
        self.controlsLayout.setObjectName(u"controlsLayout")
        self.controlsLayout.setContentsMargins(14, 8, 14, 8)
        self.modelLabel = QLabel(self.controlPanel)
        self.modelLabel.setObjectName(u"modelLabel")
        self.modelLabel.setProperty(u"role", u"muted")

        self.controlsLayout.addWidget(self.modelLabel)

        self.recipeCombo = QComboBox(self.controlPanel)
        self.recipeCombo.setObjectName(u"recipeCombo")
        self.recipeCombo.setMinimumSize(QSize(152, 30))

        self.controlsLayout.addWidget(self.recipeCombo)

        self.recipeDetail = QLabel(self.controlPanel)
        self.recipeDetail.setObjectName(u"recipeDetail")
        self.recipeDetail.setProperty(u"role", u"muted")

        self.controlsLayout.addWidget(self.recipeDetail)

        self.toolbarSpace = QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.controlsLayout.addItem(self.toolbarSpace)

        self.startButton = QPushButton(self.controlPanel)
        self.startButton.setObjectName(u"startButton")

        self.controlsLayout.addWidget(self.startButton)

        self.stopButton = QPushButton(self.controlPanel)
        self.stopButton.setObjectName(u"stopButton")

        self.controlsLayout.addWidget(self.stopButton)

        self.saveButton = QPushButton(self.controlPanel)
        self.saveButton.setObjectName(u"saveButton")

        self.controlsLayout.addWidget(self.saveButton)


        self.rootLayout.addWidget(self.controlPanel)

        self.metricsLayout = QHBoxLayout()
        self.metricsLayout.setSpacing(10)
        self.metricsLayout.setObjectName(u"metricsLayout")
        self.rateCard = QFrame(CaptureView)
        self.rateCard.setObjectName(u"rateCard")
        self.rateCard.setProperty(u"role", u"panel")
        self.rateLayout = QVBoxLayout(self.rateCard)
        self.rateLayout.setSpacing(3)
        self.rateLayout.setObjectName(u"rateLayout")
        self.rateLayout.setContentsMargins(13, 10, 12, 10)
        self.rateCaption = QLabel(self.rateCard)
        self.rateCaption.setObjectName(u"rateCaption")
        self.rateCaption.setProperty(u"role", u"muted")

        self.rateLayout.addWidget(self.rateCaption)

        self.rateNumberLayout = QHBoxLayout()
        self.rateNumberLayout.setSpacing(7)
        self.rateNumberLayout.setObjectName(u"rateNumberLayout")
        self.rateValue = QLabel(self.rateCard)
        self.rateValue.setObjectName(u"rateValue")
        self.rateValue.setProperty(u"role", u"measurement")

        self.rateNumberLayout.addWidget(self.rateValue)

        self.rateUnit = QLabel(self.rateCard)
        self.rateUnit.setObjectName(u"rateUnit")
        self.rateUnit.setProperty(u"role", u"unit")

        self.rateNumberLayout.addWidget(self.rateUnit)

        self.rateSpace = QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.rateNumberLayout.addItem(self.rateSpace)


        self.rateLayout.addLayout(self.rateNumberLayout)


        self.metricsLayout.addWidget(self.rateCard)

        self.rpmCard = QFrame(CaptureView)
        self.rpmCard.setObjectName(u"rpmCard")
        self.rpmCard.setProperty(u"role", u"panel")
        self.rpmLayout = QVBoxLayout(self.rpmCard)
        self.rpmLayout.setSpacing(3)
        self.rpmLayout.setObjectName(u"rpmLayout")
        self.rpmLayout.setContentsMargins(13, 10, 12, 10)
        self.rpmCaption = QLabel(self.rpmCard)
        self.rpmCaption.setObjectName(u"rpmCaption")
        self.rpmCaption.setProperty(u"role", u"muted")

        self.rpmLayout.addWidget(self.rpmCaption)

        self.rpmNumberLayout = QHBoxLayout()
        self.rpmNumberLayout.setSpacing(7)
        self.rpmNumberLayout.setObjectName(u"rpmNumberLayout")
        self.rpmValue = QLabel(self.rpmCard)
        self.rpmValue.setObjectName(u"rpmValue")
        self.rpmValue.setProperty(u"role", u"measurement")

        self.rpmNumberLayout.addWidget(self.rpmValue)

        self.rpmUnit = QLabel(self.rpmCard)
        self.rpmUnit.setObjectName(u"rpmUnit")
        self.rpmUnit.setProperty(u"role", u"unit")

        self.rpmNumberLayout.addWidget(self.rpmUnit)

        self.rpmSpace = QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.rpmNumberLayout.addItem(self.rpmSpace)


        self.rpmLayout.addLayout(self.rpmNumberLayout)


        self.metricsLayout.addWidget(self.rpmCard)

        self.phasorCard = QFrame(CaptureView)
        self.phasorCard.setObjectName(u"phasorCard")
        self.phasorCard.setProperty(u"role", u"panel")
        self.phasorLayout = QVBoxLayout(self.phasorCard)
        self.phasorLayout.setSpacing(3)
        self.phasorLayout.setObjectName(u"phasorLayout")
        self.phasorLayout.setContentsMargins(13, 10, 12, 10)
        self.phasorCaption = QLabel(self.phasorCard)
        self.phasorCaption.setObjectName(u"phasorCaption")
        self.phasorCaption.setProperty(u"role", u"muted")

        self.phasorLayout.addWidget(self.phasorCaption)

        self.phasorNumberLayout = QHBoxLayout()
        self.phasorNumberLayout.setSpacing(7)
        self.phasorNumberLayout.setObjectName(u"phasorNumberLayout")
        self.phasorValue = QLabel(self.phasorCard)
        self.phasorValue.setObjectName(u"phasorValue")
        self.phasorValue.setProperty(u"role", u"measurement")

        self.phasorNumberLayout.addWidget(self.phasorValue)

        self.phasorUnit = QLabel(self.phasorCard)
        self.phasorUnit.setObjectName(u"phasorUnit")
        self.phasorUnit.setProperty(u"role", u"unit")

        self.phasorNumberLayout.addWidget(self.phasorUnit)

        self.phasorSpace = QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.phasorNumberLayout.addItem(self.phasorSpace)


        self.phasorLayout.addLayout(self.phasorNumberLayout)


        self.metricsLayout.addWidget(self.phasorCard)

        self.deltaCard = QFrame(CaptureView)
        self.deltaCard.setObjectName(u"deltaCard")
        self.deltaCard.setProperty(u"role", u"panel")
        self.deltaLayout = QVBoxLayout(self.deltaCard)
        self.deltaLayout.setSpacing(3)
        self.deltaLayout.setObjectName(u"deltaLayout")
        self.deltaLayout.setContentsMargins(13, 10, 12, 10)
        self.deltaCaption = QLabel(self.deltaCard)
        self.deltaCaption.setObjectName(u"deltaCaption")
        self.deltaCaption.setProperty(u"role", u"muted")

        self.deltaLayout.addWidget(self.deltaCaption)

        self.deltaNumberLayout = QHBoxLayout()
        self.deltaNumberLayout.setSpacing(7)
        self.deltaNumberLayout.setObjectName(u"deltaNumberLayout")
        self.deltaValue = QLabel(self.deltaCard)
        self.deltaValue.setObjectName(u"deltaValue")
        self.deltaValue.setProperty(u"role", u"measurement")

        self.deltaNumberLayout.addWidget(self.deltaValue)

        self.deltaUnit = QLabel(self.deltaCard)
        self.deltaUnit.setObjectName(u"deltaUnit")
        self.deltaUnit.setProperty(u"role", u"unit")

        self.deltaNumberLayout.addWidget(self.deltaUnit)

        self.deltaSpace = QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.deltaNumberLayout.addItem(self.deltaSpace)


        self.deltaLayout.addLayout(self.deltaNumberLayout)


        self.metricsLayout.addWidget(self.deltaCard)

        self.metricsLayout.setStretch(0, 1)
        self.metricsLayout.setStretch(1, 1)
        self.metricsLayout.setStretch(2, 1)
        self.metricsLayout.setStretch(3, 1)

        self.rootLayout.addLayout(self.metricsLayout)

        self.bodyLayout = QHBoxLayout()
        self.bodyLayout.setSpacing(12)
        self.bodyLayout.setObjectName(u"bodyLayout")
        self.plotsLayout = QVBoxLayout()
        self.plotsLayout.setSpacing(12)
        self.plotsLayout.setObjectName(u"plotsLayout")
        self.bemfCard = QFrame(CaptureView)
        self.bemfCard.setObjectName(u"bemfCard")
        self.bemfCard.setProperty(u"role", u"panel")
        self.bemfLayout = QVBoxLayout(self.bemfCard)
        self.bemfLayout.setSpacing(7)
        self.bemfLayout.setObjectName(u"bemfLayout")
        self.bemfLayout.setContentsMargins(14, 11, 14, 10)
        self.bemfHeading = QHBoxLayout()
        self.bemfHeading.setSpacing(10)
        self.bemfHeading.setObjectName(u"bemfHeading")
        self.bemfTitle = QLabel(self.bemfCard)
        self.bemfTitle.setObjectName(u"bemfTitle")
        self.bemfTitle.setProperty(u"role", u"section")

        self.bemfHeading.addWidget(self.bemfTitle)

        self.bemfSpace = QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.bemfHeading.addItem(self.bemfSpace)

        self.bemfCaption = QLabel(self.bemfCard)
        self.bemfCaption.setObjectName(u"bemfCaption")
        self.bemfCaption.setProperty(u"role", u"muted")

        self.bemfHeading.addWidget(self.bemfCaption)


        self.bemfLayout.addLayout(self.bemfHeading)

        self.bemfPlotHost = QWidget(self.bemfCard)
        self.bemfPlotHost.setObjectName(u"bemfPlotHost")
        self.bemfPlotHost.setMinimumSize(QSize(0, 95))
        self.bemfPlotLayout = QVBoxLayout(self.bemfPlotHost)
        self.bemfPlotLayout.setObjectName(u"bemfPlotLayout")
        self.bemfPlotLayout.setContentsMargins(0, 0, 0, 0)

        self.bemfLayout.addWidget(self.bemfPlotHost)

        self.bemfLayout.setStretch(1, 1)

        self.plotsLayout.addWidget(self.bemfCard)

        self.hallCard = QFrame(CaptureView)
        self.hallCard.setObjectName(u"hallCard")
        self.hallCard.setProperty(u"role", u"panel")
        self.hallLayout = QVBoxLayout(self.hallCard)
        self.hallLayout.setSpacing(7)
        self.hallLayout.setObjectName(u"hallLayout")
        self.hallLayout.setContentsMargins(14, 11, 14, 10)
        self.hallHeading = QHBoxLayout()
        self.hallHeading.setSpacing(10)
        self.hallHeading.setObjectName(u"hallHeading")
        self.hallTitle = QLabel(self.hallCard)
        self.hallTitle.setObjectName(u"hallTitle")
        self.hallTitle.setProperty(u"role", u"section")

        self.hallHeading.addWidget(self.hallTitle)

        self.hallSpace = QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.hallHeading.addItem(self.hallSpace)

        self.hallCaption = QLabel(self.hallCard)
        self.hallCaption.setObjectName(u"hallCaption")
        self.hallCaption.setProperty(u"role", u"muted")

        self.hallHeading.addWidget(self.hallCaption)


        self.hallLayout.addLayout(self.hallHeading)

        self.hallPlotHost = QWidget(self.hallCard)
        self.hallPlotHost.setObjectName(u"hallPlotHost")
        self.hallPlotHost.setMinimumSize(QSize(0, 95))
        self.hallPlotLayout = QVBoxLayout(self.hallPlotHost)
        self.hallPlotLayout.setObjectName(u"hallPlotLayout")
        self.hallPlotLayout.setContentsMargins(0, 0, 0, 0)

        self.hallLayout.addWidget(self.hallPlotHost)

        self.hallLayout.setStretch(1, 1)

        self.plotsLayout.addWidget(self.hallCard)

        self.plotsLayout.setStretch(0, 3)
        self.plotsLayout.setStretch(1, 2)

        self.bodyLayout.addLayout(self.plotsLayout)

        self.signalCard = QFrame(CaptureView)
        self.signalCard.setObjectName(u"signalCard")
        self.signalCard.setProperty(u"role", u"panel")
        self.signalCard.setMinimumSize(QSize(215, 0))
        self.signalCard.setMaximumSize(QSize(285, 16777215))
        self.signalsLayout = QVBoxLayout(self.signalCard)
        self.signalsLayout.setSpacing(10)
        self.signalsLayout.setObjectName(u"signalsLayout")
        self.signalsLayout.setContentsMargins(15, 13, 15, 13)
        self.signalHeading = QLabel(self.signalCard)
        self.signalHeading.setObjectName(u"signalHeading")
        self.signalHeading.setProperty(u"role", u"section")

        self.signalsLayout.addWidget(self.signalHeading)

        self.bemfReadingsTitle = QLabel(self.signalCard)
        self.bemfReadingsTitle.setObjectName(u"bemfReadingsTitle")
        self.bemfReadingsTitle.setProperty(u"role", u"muted")

        self.signalsLayout.addWidget(self.bemfReadingsTitle)

        self.bemfGrid = QGridLayout()
        self.bemfGrid.setObjectName(u"bemfGrid")
        self.bemfGrid.setVerticalSpacing(8)
        self.bemfGrid.setHorizontalSpacing(14)
        self.bemfUChannel = QLabel(self.signalCard)
        self.bemfUChannel.setObjectName(u"bemfUChannel")
        self.bemfUChannel.setProperty(u"role", u"signal0")

        self.bemfGrid.addWidget(self.bemfUChannel, 0, 0, 1, 1)

        self.bemfUValue = QLabel(self.signalCard)
        self.bemfUValue.setObjectName(u"bemfUValue")
        self.bemfUValue.setProperty(u"role", u"channelValue")
        self.bemfUValue.setAlignment(Qt.AlignRight|Qt.AlignVCenter)

        self.bemfGrid.addWidget(self.bemfUValue, 0, 1, 1, 1)

        self.bemfVChannel = QLabel(self.signalCard)
        self.bemfVChannel.setObjectName(u"bemfVChannel")
        self.bemfVChannel.setProperty(u"role", u"signal1")

        self.bemfGrid.addWidget(self.bemfVChannel, 1, 0, 1, 1)

        self.bemfVValue = QLabel(self.signalCard)
        self.bemfVValue.setObjectName(u"bemfVValue")
        self.bemfVValue.setProperty(u"role", u"channelValue")
        self.bemfVValue.setAlignment(Qt.AlignRight|Qt.AlignVCenter)

        self.bemfGrid.addWidget(self.bemfVValue, 1, 1, 1, 1)

        self.bemfWChannel = QLabel(self.signalCard)
        self.bemfWChannel.setObjectName(u"bemfWChannel")
        self.bemfWChannel.setProperty(u"role", u"signal2")

        self.bemfGrid.addWidget(self.bemfWChannel, 2, 0, 1, 1)

        self.bemfWValue = QLabel(self.signalCard)
        self.bemfWValue.setObjectName(u"bemfWValue")
        self.bemfWValue.setProperty(u"role", u"channelValue")
        self.bemfWValue.setAlignment(Qt.AlignRight|Qt.AlignVCenter)

        self.bemfGrid.addWidget(self.bemfWValue, 2, 1, 1, 1)

        self.bemfGrid.setColumnStretch(0, 1)

        self.signalsLayout.addLayout(self.bemfGrid)

        self.signalDivider = QFrame(self.signalCard)
        self.signalDivider.setObjectName(u"signalDivider")
        self.signalDivider.setFrameShape(QFrame.HLine)

        self.signalsLayout.addWidget(self.signalDivider)

        self.hallReadingsTitle = QLabel(self.signalCard)
        self.hallReadingsTitle.setObjectName(u"hallReadingsTitle")
        self.hallReadingsTitle.setProperty(u"role", u"muted")

        self.signalsLayout.addWidget(self.hallReadingsTitle)

        self.hallGrid = QGridLayout()
        self.hallGrid.setObjectName(u"hallGrid")
        self.hallGrid.setVerticalSpacing(8)
        self.hallGrid.setHorizontalSpacing(14)
        self.hallAChannel = QLabel(self.signalCard)
        self.hallAChannel.setObjectName(u"hallAChannel")
        self.hallAChannel.setProperty(u"role", u"signal0")

        self.hallGrid.addWidget(self.hallAChannel, 0, 0, 1, 1)

        self.hallAValue = QLabel(self.signalCard)
        self.hallAValue.setObjectName(u"hallAValue")
        self.hallAValue.setProperty(u"role", u"channelValue")
        self.hallAValue.setAlignment(Qt.AlignRight|Qt.AlignVCenter)

        self.hallGrid.addWidget(self.hallAValue, 0, 1, 1, 1)

        self.hallBChannel = QLabel(self.signalCard)
        self.hallBChannel.setObjectName(u"hallBChannel")
        self.hallBChannel.setProperty(u"role", u"signal1")

        self.hallGrid.addWidget(self.hallBChannel, 1, 0, 1, 1)

        self.hallBValue = QLabel(self.signalCard)
        self.hallBValue.setObjectName(u"hallBValue")
        self.hallBValue.setProperty(u"role", u"channelValue")
        self.hallBValue.setAlignment(Qt.AlignRight|Qt.AlignVCenter)

        self.hallGrid.addWidget(self.hallBValue, 1, 1, 1, 1)

        self.hallCChannel = QLabel(self.signalCard)
        self.hallCChannel.setObjectName(u"hallCChannel")
        self.hallCChannel.setProperty(u"role", u"signal2")

        self.hallGrid.addWidget(self.hallCChannel, 2, 0, 1, 1)

        self.hallCValue = QLabel(self.signalCard)
        self.hallCValue.setObjectName(u"hallCValue")
        self.hallCValue.setProperty(u"role", u"channelValue")
        self.hallCValue.setAlignment(Qt.AlignRight|Qt.AlignVCenter)

        self.hallGrid.addWidget(self.hallCValue, 2, 1, 1, 1)

        self.hallGrid.setColumnStretch(0, 1)

        self.signalsLayout.addLayout(self.hallGrid)

        self.signalBottomSpace = QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)

        self.signalsLayout.addItem(self.signalBottomSpace)

        self.analysisBox = QFrame(self.signalCard)
        self.analysisBox.setObjectName(u"analysisBox")
        self.analysisBox.setProperty(u"role", u"analysis")
        self.analysisLayout = QVBoxLayout(self.analysisBox)
        self.analysisLayout.setSpacing(5)
        self.analysisLayout.setObjectName(u"analysisLayout")
        self.analysisLayout.setContentsMargins(11, 9, 11, 9)
        self.analysisHeading = QLabel(self.analysisBox)
        self.analysisHeading.setObjectName(u"analysisHeading")
        self.analysisHeading.setProperty(u"role", u"section")

        self.analysisLayout.addWidget(self.analysisHeading)

        self.analysisNote = QLabel(self.analysisBox)
        self.analysisNote.setObjectName(u"analysisNote")
        self.analysisNote.setProperty(u"role", u"muted")
        self.analysisNote.setWordWrap(True)

        self.analysisLayout.addWidget(self.analysisNote)


        self.signalsLayout.addWidget(self.analysisBox)


        self.bodyLayout.addWidget(self.signalCard)

        self.bodyLayout.setStretch(0, 4)
        self.bodyLayout.setStretch(1, 1)

        self.rootLayout.addLayout(self.bodyLayout)

        self.footerLayout = QHBoxLayout()
        self.footerLayout.setSpacing(12)
        self.footerLayout.setObjectName(u"footerLayout")
        self.messageLabel = QLabel(CaptureView)
        self.messageLabel.setObjectName(u"messageLabel")
        self.messageLabel.setProperty(u"role", u"muted")
        self.messageLabel.setWordWrap(True)

        self.footerLayout.addWidget(self.messageLabel)

        self.frameDetail = QLabel(CaptureView)
        self.frameDetail.setObjectName(u"frameDetail")
        self.frameDetail.setProperty(u"role", u"muted")

        self.footerLayout.addWidget(self.frameDetail)

        self.footerLayout.setStretch(0, 1)

        self.rootLayout.addLayout(self.footerLayout)

        self.rootLayout.setStretch(3, 1)
#if QT_CONFIG(shortcut)
        self.modelLabel.setBuddy(self.recipeCombo)
#endif // QT_CONFIG(shortcut)

        self.retranslateUi(CaptureView)

        QMetaObject.connectSlotsByName(CaptureView)
    # setupUi

    def retranslateUi(self, CaptureView):
        self.pageTitle.setText(QCoreApplication.translate("CaptureView", u"\u970d\u5c14\u78c1\u94a2\u5b9e\u6d4b", None))
        self.deviceDetail.setText(QCoreApplication.translate("CaptureView", u"LabJack T7", None))
        self.connectionBadge.setText(QCoreApplication.translate("CaptureView", u"\u672a\u8fde\u63a5", None))
        self.modelLabel.setText(QCoreApplication.translate("CaptureView", u"\u673a\u578b", None))
        self.recipeDetail.setText("")
        self.startButton.setText(QCoreApplication.translate("CaptureView", u"\u5f00\u59cb\u91c7\u96c6", None))
#if QT_CONFIG(tooltip)
        self.startButton.setToolTip(QCoreApplication.translate("CaptureView", u"\u8fde\u7eed\u8bfb\u53d6 LabJack T7", None))
#endif // QT_CONFIG(tooltip)
        self.stopButton.setText(QCoreApplication.translate("CaptureView", u"\u505c\u6b62\u91c7\u96c6", None))
#if QT_CONFIG(tooltip)
        self.stopButton.setToolTip(QCoreApplication.translate("CaptureView", u"\u505c\u6b62 T7 \u91c7\u96c6\u5e76\u4fdd\u7559\u6700\u540e\u4e00\u5e27", None))
#endif // QT_CONFIG(tooltip)
        self.saveButton.setText(QCoreApplication.translate("CaptureView", u"\u4fdd\u5b58\u5f53\u524d\u5e27", None))
#if QT_CONFIG(tooltip)
        self.saveButton.setToolTip(QCoreApplication.translate("CaptureView", u"\u4fdd\u5b58\u5f53\u524d\u663e\u793a\u7684\u5b9e\u6d4b\u539f\u59cb\u6570\u636e", None))
#endif // QT_CONFIG(tooltip)
        self.rateCaption.setText(QCoreApplication.translate("CaptureView", u"\u5b9e\u9645\u626b\u63cf\u7387", None))
        self.rateValue.setText(QCoreApplication.translate("CaptureView", u"\u2014", None))
        self.rateUnit.setText(QCoreApplication.translate("CaptureView", u"\u6b21/\u79d2", None))
        self.rpmCaption.setText(QCoreApplication.translate("CaptureView", u"\u5b9e\u6d4b\u8f6c\u901f", None))
        self.rpmValue.setText(QCoreApplication.translate("CaptureView", u"\u2014", None))
        self.rpmUnit.setText(QCoreApplication.translate("CaptureView", u"rpm", None))
        self.phasorCaption.setText(QCoreApplication.translate("CaptureView", u"\u540c\u6b65\u76f8\u91cf\u89d2", None))
        self.phasorValue.setText(QCoreApplication.translate("CaptureView", u"\u2014", None))
        self.phasorUnit.setText(QCoreApplication.translate("CaptureView", u"\u00b0", None))
        self.deltaCaption.setText(QCoreApplication.translate("CaptureView", u"\u8ddd\u76ee\u6807\u7535\u89d2", None))
        self.deltaValue.setText(QCoreApplication.translate("CaptureView", u"\u2014", None))
        self.deltaUnit.setText(QCoreApplication.translate("CaptureView", u"\u00b0", None))
        self.bemfTitle.setText(QCoreApplication.translate("CaptureView", u"\u4e09\u76f8\u53cd\u7535\u52bf", None))
        self.bemfCaption.setText(QCoreApplication.translate("CaptureView", u"T7 \u7aef\u7535\u538b", None))
        self.hallTitle.setText(QCoreApplication.translate("CaptureView", u"\u970d\u5c14\u4fe1\u53f7", None))
        self.hallCaption.setText(QCoreApplication.translate("CaptureView", u"\u903b\u8f91\u7535\u5e73", None))
        self.signalHeading.setText(QCoreApplication.translate("CaptureView", u"\u901a\u9053\u8bfb\u6570", None))
        self.bemfReadingsTitle.setText(QCoreApplication.translate("CaptureView", u"\u53cd\u7535\u52bf\u5cf0\u5cf0\u503c", None))
        self.bemfUChannel.setText(QCoreApplication.translate("CaptureView", u"U  \u00b7  AIN0", None))
        self.bemfUValue.setText(QCoreApplication.translate("CaptureView", u"\u2014", None))
        self.bemfVChannel.setText(QCoreApplication.translate("CaptureView", u"V  \u00b7  AIN1", None))
        self.bemfVValue.setText(QCoreApplication.translate("CaptureView", u"\u2014", None))
        self.bemfWChannel.setText(QCoreApplication.translate("CaptureView", u"W  \u00b7  AIN2", None))
        self.bemfWValue.setText(QCoreApplication.translate("CaptureView", u"\u2014", None))
        self.hallReadingsTitle.setText(QCoreApplication.translate("CaptureView", u"\u970d\u5c14\u672b\u6837", None))
        self.hallAChannel.setText(QCoreApplication.translate("CaptureView", u"A  \u00b7  FIO0", None))
        self.hallAValue.setText(QCoreApplication.translate("CaptureView", u"\u2014", None))
        self.hallBChannel.setText(QCoreApplication.translate("CaptureView", u"B  \u00b7  FIO1", None))
        self.hallBValue.setText(QCoreApplication.translate("CaptureView", u"\u2014", None))
        self.hallCChannel.setText(QCoreApplication.translate("CaptureView", u"C  \u00b7  FIO2", None))
        self.hallCValue.setText(QCoreApplication.translate("CaptureView", u"\u2014", None))
        self.analysisHeading.setText(QCoreApplication.translate("CaptureView", u"\u6d4b\u89d2\u72b6\u6001", None))
        self.analysisNote.setText(QCoreApplication.translate("CaptureView", u"\u7b49\u5f85\u91c7\u96c6", None))
        self.messageLabel.setText(QCoreApplication.translate("CaptureView", u"\u5728\u5de5\u88c5\u4fa7\u624b\u52a8\u53cd\u62d6\uff0c\u70b9\u51fb\u5f00\u59cb\u91c7\u96c6\u67e5\u770b\u6ce2\u5f62\u3002", None))
        self.frameDetail.setText(QCoreApplication.translate("CaptureView", u"\u7b49\u5f85\u9996\u5e27", None))
        pass
    # retranslateUi

