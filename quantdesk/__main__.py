"""GUI and reproducible research entry points."""
import argparse
import json
from logging.handlers import RotatingFileHandler
import logging
import os
from pathlib import Path

from .service import Service

ROOT=Path(__file__).resolve().parent.parent

def main():
    parser=argparse.ArgumentParser(description='QuantDesk local trading research')
    local=Path(os.environ.get('LOCALAPPDATA',Path.home()/'.local'/'share'))/'QuantDesk'
    parser.add_argument('--db',type=Path,default=local/'quantdesk.sqlite')
    parser.add_argument('command',choices=['gui','init','example','research','replay','train'],default='gui',nargs='?')
    parser.add_argument('--suite',choices=['baseline','xgboost','deep'],default='baseline')
    parser.add_argument('--steps',type=int,default=10)
    parser.add_argument('--smoke',action='store_true',help='Launch the GUI and close automatically')
    args=parser.parse_args()
    if not 1<=args.steps<=10000:
        parser.error('--steps must be 1–10000')
    service=Service(args.db)
    handler=RotatingFileHandler(args.db.parent/'quantdesk.log',maxBytes=2_000_000,backupCount=3,encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(name)s %(message)s'))
    logging.basicConfig(level=logging.INFO,handlers=[handler])

    if args.command in {'gui','example','research','replay','train'}:
        service.demo(ROOT/'examples'/'synthetic_daily.csv')
    spec=dict(symbol='DEMO',source='Demo',frame='1d',watch=['DEMO'],sector='Demo',
              names=['Trend following'])
    if args.command=='gui':
        from .gui import QApplication, Window, QTimer
        app=QApplication([])
        window=Window(service)
        window.show()
        if args.smoke:
            def finish():
                if window.busy:
                    QTimer.singleShot(100,finish)
                else:
                    window.close()
            QTimer.singleShot(250,finish)
        return app.exec()
    if args.command=='init':
        result=service.view('System Health')
    elif args.command in {'example','research'}:
        result=service.backtest(spec,args.command=='research')
    elif args.command=='replay':
        for _ in range(args.steps):
            result=service.replay(spec)
    else:
        result=service.train(spec,args.suite)
    print(json.dumps(result,default=str,indent=2,ensure_ascii=False))
    return 0

if __name__=='__main__':
    raise SystemExit(main())
