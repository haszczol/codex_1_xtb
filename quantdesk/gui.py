"""PySide6 desktop shell. Work runs serially off the GUI thread."""
from urllib.parse import urlsplit

import pyqtgraph as pg
from PySide6.QtCore import QObject, QThread, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QColor, QPainter, QPicture
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QMainWindow, QMessageBox,
    QPushButton, QSpinBox, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

PAGES = ['Dashboard','Market Scanner','Interactive Charts','Trading Signals','Portfolio',
         'Open Positions','Transaction History','AI Analysis','Financial News','Economic Calendar',
         'Strategy Manager','Backtesting','Paper Trading','Risk Management','System Health','Settings']

DARK = """
QWidget { background:#121925; color:#e6edf6; font: 14px 'Segoe UI'; }
QLineEdit, QComboBox, QSpinBox, QTreeWidget, QListWidget { background:#1a2636; border:1px solid #31445b; padding:6px; }
QListWidget::item { padding:8px; }
QHeaderView::section { background:#223448; color:#edf3fa; padding:8px; border:0; }
QTreeWidget::item { padding:3px; }
QListWidget::item:selected { background:#274561; color:white; }
QPushButton { background:#253b50; padding:7px 12px; border:1px solid #3b5870; border-radius:4px; }
QPushButton:hover { background:#375670; }
QPushButton:disabled { color:#8293a5; }
QPushButton#stop { background:#a22d39; color:white; }
"""

class Work(QObject):
    result=Signal(str,object)
    @Slot(str,object)
    def run(self,key,fn):
        try:
            self.result.emit(key,fn())
        except Exception as exc:
            import logging
            # Provider exception strings can contain credentials in URLs.
            logging.getLogger(__name__).error("job=%s error=%s",key,type(exc).__name__)
            self.result.emit(key,{'error':str(exc)})

class Candles(pg.GraphicsObject):
    def __init__(self,bars):
        super().__init__()
        self.picture=QPicture()
        painter=QPainter(self.picture)
        from PySide6.QtCore import QLineF, QRectF
        for i,(o,h,l,c) in enumerate(bars[['o','h','l','c']].itertuples(index=False,name=None)):
            color='#31c6a4' if c>=o else '#fa7282'
            painter.setPen(pg.mkPen(color))
            painter.setBrush(QColor(color))
            painter.drawLine(QLineF(i,l,i,h))
            painter.drawRect(QRectF(i-.28,min(o,c),.56,max(abs(c-o),c*.00001)))
        painter.end()
    def paint(self,painter,*args):
        painter.drawPicture(0,0,self.picture)
    def boundingRect(self):
        from PySide6.QtCore import QRectF
        return QRectF(self.picture.boundingRect())

class Window(QMainWindow):
    job=Signal(str,object)
    def __init__(self,service):
        super().__init__()
        self.service=service
        self.setWindowTitle('QuantDesk')
        self.resize(1340,850)
        self.busy=False
        self.thread=QThread(self)
        self.worker=Work()
        self.worker.moveToThread(self.thread)
        self.job.connect(self.worker.run)
        self.worker.result.connect(self.show_result)
        self.thread.start()
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.scheduled)
        self.pages={}
        self.outputs={}
        self.all_results={}
        root=QWidget()
        self.setCentralWidget(root)
        outer=QVBoxLayout(root)
        header=QHBoxLayout()
        title=QLabel('QUANTDESK')
        title.setStyleSheet('font-size:22px; font-weight:700; padding:8px;')
        header.addWidget(title)
        header.addStretch()
        self.query=QLineEdit()
        self.query.setPlaceholderText('Filter current results')
        self.query.setClearButtonEnabled(True)
        self.query.textChanged.connect(self.apply_filter)
        header.addWidget(self.query)
        self.mode=QComboBox()
        self.mode.addItems(['Paper Trading','Monitoring','XTB Manual'])
        self.mode.setCurrentText(self.service.mode())
        self.mode.currentTextChanged.connect(self.change_mode)
        header.addWidget(self.mode)
        stop=QPushButton('Emergency STOP')
        stop.setObjectName('stop')
        stop.clicked.connect(self.stop)
        header.addWidget(stop)
        outer.addLayout(header)
        body=QHBoxLayout()
        outer.addLayout(body,1)
        self.nav=QListWidget()
        self.nav.setFixedWidth(205)
        self.nav.addItems(PAGES)
        body.addWidget(self.nav)
        self.stack=QStackedWidget()
        body.addWidget(self.stack,1)
        for name in PAGES:
            page=QWidget()
            layout=QVBoxLayout(page)
            heading=QLabel(name)
            heading.setStyleSheet('font-size:23px; font-weight:600; padding:5px;')
            layout.addWidget(heading)
            self.pages[name]=layout
            self.stack.addWidget(page)
        self.nav.currentRowChanged.connect(self.select)
        self.build()
        for name in PAGES:
            tree=QTreeWidget()
            tree.setHeaderLabels(['Field','Value'])
            tree.setColumnWidth(0,285)
            tree.setUniformRowHeights(True)
            tree.itemDoubleClicked.connect(self.open_link)
            self.outputs[name]=tree
            self.pages[name].addWidget(tree,1)
        preferences=self.service.preferences()
        saved=preferences.get('selection',{})
        if saved:
            self.symbol.setText(saved['symbol'])
            self.source.setText(saved['source'])
            self.sector.setText(saved['sector'])
            self.watchlist.setText(','.join(saved['watch']))
            self.names.setText(','.join(saved['names']))
            self.frame.setCurrentText(saved['frame'])
        self.interval.setValue(preferences.get('interval',0))
        self.nav.setCurrentRow(0)
        self.apply_theme(preferences.get('dark',True))

    def build(self):
        self.symbol=QLineEdit('DEMO')
        self.frame=QComboBox()
        from .market import FRAMES
        self.frame.addItems(FRAMES)
        self.frame.setCurrentText('1d')
        self.source=QLineEdit('Demo')
        self.names=QLineEdit('Trend following,Breakout')
        self.sector=QLineEdit('Unclassified')
        self.watchlist=QLineEdit('DEMO')
        self.interval=QSpinBox()
        self.interval.setRange(0,3600)
        self.interval.setSpecialValueText('Off')
        self.interval.setSuffix(' s')
        self.interval.valueChanged.connect(lambda value:self.timer.start(value*1000) if value else self.timer.stop())
        form=QFormLayout()
        for label,widget in [('Symbol',self.symbol),('Timeframe',self.frame),('Source',self.source),
                             ('Sector',self.sector),('Watchlist (comma-separated)',self.watchlist),
                             ('Scan interval (0 disables)',self.interval)]:
            form.addRow(label,widget)
        self.pages['Settings'].addLayout(form)
        self.pages['Strategy Manager'].addWidget(self.names)
        self.button('Settings','Light / dark theme',lambda:self.apply_theme(not self.dark))
        self.button('Settings','Import historical CSV',self.import_bars)
        self.button('Settings','Import instrument metadata and watchlist',self.metadata)
        self.button('Settings','Import reviewed real-time CSV',self.import_realtime)
        self.button('Settings','Approve xStation cash-stock mapping',self.mapping)
        self.button('Settings','Create SQLite backup',self.backup)
        self.button('Settings','Set starting cash',self.cash)
        self.button('Settings','Save desktop preferences',self.preferences)
        self.button('Settings','Fetch Alpha Vantage daily history',self.alpha)
        self.button('Settings','Store Alpha Vantage key in OS vault',self.secret)
        self.button('Market Scanner','Scan watchlist',lambda:self.scan('Market Scanner'))
        self.button('Paper Trading','Replay one bar per instrument',self.replay)
        self.button('Paper Trading','Queue simulated buy',self.paper_order)
        self.button('Paper Trading','Cancel pending order',self.paper_cancel)
        self.button('Trading Signals','Create XTB manual ticket',self.ticket)
        self.button('Portfolio','Import reviewed XTB snapshot JSON',self.snapshot)
        self.button('Transaction History','Import XTB Excel report',self.xtb)
        self.button('Risk Management','Review and reset STOP',self.resume)
        self.button('Risk Management','Import reviewed risk limits',self.risk_config)
        self.button('Paper Trading','Queue protective market exit',self.paper_exit)
        self.button('Backtesting','Run portfolio backtest',lambda:self.do('Backtesting',self.service.backtest,self.spec(),False))
        self.button('Backtesting','Run walk-forward research',lambda:self.do('Backtesting',self.service.backtest,self.spec(),True))
        self.button('Backtesting','Run backtest with assumptions JSON',self.backtest_config)
        self.models=QComboBox()
        self.models.addItems(['baseline','xgboost','deep'])
        self.pages['AI Analysis'].addWidget(self.models)
        self.button('AI Analysis','Train and evaluate local models',lambda:self.do('AI Analysis',self.service.train,self.spec(),self.models.currentText()))
        self.button('Financial News','Refresh publisher feeds',lambda:self.do('Financial News',self.service.news,False))
        self.button('Financial News','Summarize with localhost Ollama',lambda:self.do('Financial News',self.service.news,True))
        self.button('Economic Calendar','Import economic events CSV', self.calendar)
        self.button('Economic Calendar','Fetch FRED macro series',self.macro)
        self.button('Interactive Charts','Load candles',lambda:self.do('Interactive Charts',self.service.chart,self.spec()))
        self.chart=pg.PlotWidget()
        self.pages['Interactive Charts'].addWidget(self.chart,3)
        self.dashboard=pg.GraphicsLayoutWidget()
        self.equity=self.dashboard.addPlot(title='Equity')
        self.dashboard.nextRow()
        self.drawdown=self.dashboard.addPlot(title='Drawdown')
        self.pages['Dashboard'].addWidget(self.dashboard,3)

    def button(self,page,text,fn):
        button=QPushButton(text)
        button.clicked.connect(fn)
        self.pages[page].addWidget(button)

    def apply_theme(self,dark):
        self.dark=dark
        QApplication.instance().setStyleSheet(DARK if dark else '')
        for graph in (self.chart,self.dashboard):
            graph.setBackground('#121925' if dark else '#fff')

    def spec(self):
        return dict(symbol=self.symbol.text().strip().upper(),frame=self.frame.currentText(),
                    source=self.source.text().strip(),sector=self.sector.text().strip() or 'Unclassified',
                    names=[x.strip() for x in self.names.text().split(',') if x.strip()],
                    watch=[x.strip().upper() for x in self.watchlist.text().split(',') if x.strip()])

    def do(self,key,fn,*args):
        if not self.busy:
            self.busy=True
            self.statusBar().showMessage(f'{key} running')
            self.job.emit(key,lambda:fn(*args))

    def select(self,index):
        if index<0:
            return
        self.stack.setCurrentIndex(index)
        name=PAGES[index]
        self.apply_filter()
        if name not in {'Backtesting','AI Analysis','Interactive Charts','Market Scanner'}:
            self.do(name,self.service.view,name)

    def show_result(self,key,payload):
        self.busy=False
        self.statusBar().showMessage('Ready' if not isinstance(payload,dict) or 'error' not in payload else 'Job failed')
        if key=='Interactive Charts' and hasattr(payload,'iloc'):
            data=payload.tail(250)
            self.chart.clear()
            self.chart.addItem(Candles(data))
            ticks=[(i,str(data.index[i])[:16]) for i in range(0,len(data),max(1,len(data)//7))]
            self.chart.getAxis('bottom').setTicks([ticks])
            payload={'visible_bars':len(data),'last':str(data.index[-1]) if len(data) else None}
        if key=='Dashboard' and 'equity_curve' in payload:
            import numpy as np
            values=np.array(payload.pop('equity_curve'))
            self.equity.clear()
            self.drawdown.clear()
            if len(values):
                self.equity.plot(values,pen=pg.mkPen('#31c6a4',width=2))
                self.drawdown.plot(100*(values/np.maximum.accumulate(values)-1),pen=pg.mkPen('#fa7282',width=2))
        self.all_results[key]=payload
        self.render(key)

    @staticmethod
    def open_link(item,column):
        value=item.text(1)
        if item.text(0) in {'URL','Source URL'} and urlsplit(value).scheme=='https':
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl(value))

    def apply_filter(self):
        index=self.stack.currentIndex()
        if index>=0 and PAGES[index] in self.outputs:
            self.render(PAGES[index])

    def render(self,key):
        tree=self.outputs[key]
        tree.clear()
        query=self.query.text().casefold().strip()

        def populate(parent,label,value):
            caption=label.replace('_',' ').capitalize()
            if label=='url':
                caption='URL'
            if isinstance(value,(dict,list,tuple)):
                if query and query not in (caption+str(value)).casefold():
                    return
                item=QTreeWidgetItem(parent,[caption,f'{len(value)} entries'])
                iterator=value.items() if isinstance(value,dict) else (
                    ((str(row.get('symbol') or row.get('title') or row.get('test_start') or n+1)
                      if isinstance(row,dict) else str(n+1)),row) for n,row in enumerate(value))
                for child,entry in iterator:
                    populate(item,str(child),entry)
            else:
                display='—' if value is None else str(value)
                if query and query not in (caption+' '+display).casefold():
                    return
                item=QTreeWidgetItem(parent,[caption,display])
                item.setToolTip(1,display)

        populate(tree,key,self.all_results.get(key,{}))
        tree.expandToDepth(1 if not query else 5)

    def preferences(self):
        self.do('Settings',self.service.save_preferences,dict(selection=self.spec(),interval=self.interval.value(),dark=self.dark))

    def confirm(self,text):
        return QMessageBox.question(self,'Confirm',text)==QMessageBox.StandardButton.Yes

    def change_mode(self,value):
        if self.confirm(f'Switch to {value}?'):
            self.service.set_mode(value)
        else:
            self.mode.blockSignals(True)
            self.mode.setCurrentText(self.service.mode())
            self.mode.blockSignals(False)

    def stop(self):
        self.service.set_stop(True)
        self.statusBar().showMessage('Emergency STOP active. Simulated protective exits remain enabled.')

    def resume(self):
        if self.confirm('Reset persisted STOP after reviewing portfolio and risk?'):
            self.service.set_stop(False)
            self.do('Risk Management',self.service.view,'Risk Management')

    def choose(self,pattern):
        return QFileDialog.getOpenFileName(self,'Select import file','',pattern)[0]

    def import_bars(self):
        if path:=self.choose('CSV (*.csv)'):
            self.do('Settings',self.service.import_bars,self.spec(),path)

    def import_realtime(self):
        if (path:=self.choose('CSV (*.csv)')) and self.confirm(
                'Confirm the file is from your licensed real-time feed, matches the symbol and timeframe, and contains completed bars with executable bid and ask.'):
            self.do('Settings',self.service.import_bars,self.spec(),path,'realtime')

    def mapping(self):
        if self.confirm('Confirm the source symbol and xStation cash-stock symbol match, with USD quote currency and no leverage.'):
            self.do('Settings',self.service.approve_symbol,self.spec())

    def risk_config(self):
        if (path:=self.choose('JSON (*.json)')) and self.confirm('Apply these reviewed limits and cancel pending paper entries?'):
            self.do('Risk Management',self.service.configure_risk,path)

    def paper_exit(self):
        if self.confirm('Queue a simulated market exit at the next replay bar?'):
            self.do('Paper Trading',self.service.paper_exit,self.spec())

    def backtest_config(self):
        if path:=self.choose('JSON (*.json)'):
            self.do('Backtesting',self.service.backtest,self.spec(),False,path)

    def snapshot(self):
        if (path:=self.choose('JSON (*.json)')) and self.confirm('Replace the XTB snapshot with reviewed values?'):
            self.do('Portfolio',self.service.snapshot,path)

    def xtb(self):
        if path:=self.choose('Excel (*.xlsx)'):
            self.do('Transaction History',self.service.xtb,path)

    def metadata(self):
        if path:=self.choose('CSV (*.csv)'):
            self.do('Settings',self.service.watchlist,path)

    def macro(self):
        from PySide6.QtWidgets import QInputDialog
        value,ok=QInputDialog.getText(self,'FRED series','Series ID',text='FEDFUNDS')
        if ok:
            self.do('Economic Calendar',self.service.macro,value.strip().upper())

    def calendar(self):
        if path:=self.choose('CSV (*.csv)'):
            self.do('Economic Calendar',self.service.calendar,path)

    def backup(self):
        if path:=QFileDialog.getSaveFileName(self,'New SQLite backup','','SQLite (*.sqlite)')[0]:
            self.do('Settings',self.service.backup,path)

    def cash(self):
        from PySide6.QtWidgets import QInputDialog
        value,ok=QInputDialog.getText(self,'Paper capital','Starting cash (before first replay)')
        if ok and self.confirm('Set the starting cash for the paper account?'):
            self.do('Settings',self.service.starting_cash,value)

    def alpha(self):
        self.do('Settings',self.service.alpha,self.spec())

    def secret(self):
        from PySide6.QtWidgets import QInputDialog
        value,ok=QInputDialog.getText(self,'OS vault','API key',QLineEdit.EchoMode.Password)
        if ok and value:
            self.do('Settings',self.service.secret,value)

    def paper_order(self):
        from PySide6.QtWidgets import QInputDialog
        value,ok=QInputDialog.getText(self,'Simulated buy','Limit price (blank for market)')
        if ok:
            self.do('Paper Trading',self.service.paper_order,self.spec(),value)

    def paper_cancel(self):
        from PySide6.QtWidgets import QInputDialog
        value,ok=QInputDialog.getText(self,'Cancel simulated order','Pending order ID')
        if ok:
            self.do('Paper Trading',self.service.paper_cancel,value)

    def scan(self,key):
        self.do(key,self.service.scan,self.spec())

    def scheduled(self):
        self.replay() if self.mode.currentText()=='Paper Trading' else self.scan('Market Scanner')

    def replay(self):
        self.do('Paper Trading',self.service.replay,self.spec())

    def ticket(self):
        self.do('Trading Signals',self.service.ticket,self.spec())

    def closeEvent(self,event):
        if self.busy:
            event.ignore()
            self.statusBar().showMessage('Wait for the current job to finish before closing')
            return
        self.thread.quit()
        self.thread.wait()
        super().closeEvent(event)
