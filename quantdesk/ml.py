"""Research-only calibrated baselines with purged chronological folds."""
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.frozen import FrozenEstimator
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from .indicators import features

def evaluate(bars, horizon=5, suite="baseline"):
    if len(bars)<400 or not 1<=horizon<=20:
        raise ValueError('Need 400 bars and a horizon between 1 and 20')
    f=features(bars)
    cols=['return','rsi','adx','volatility','relative_volume']
    x=f[cols].replace([np.inf,-np.inf],np.nan)
    x['normalized_atr']=f.atr/bars.c
    x['normalized_momentum']=f.macd/bars.c
    y=bars.c.shift(-horizon)>bars.c
    valid=x.notna().all(axis=1)
    valid.iloc[-horizon:]=False
    x,y=x.loc[valid],y.loc[valid].astype(int)
    if len(x)<300:
        raise ValueError('Insufficient complete features')
    if suite not in {'baseline','xgboost','deep'}:
        raise ValueError('Unknown model suite')
    sequence=None
    if suite=='deep':
        window=24
        # Preserve missing-bar locations when forming sequences.
        raw=f[cols].copy()
        raw['normalized_atr']=f.atr/bars.c
        raw['normalized_momentum']=f.macd/bars.c
        arr=np.lib.stride_tricks.sliding_window_view(raw.to_numpy(),window,axis=0).swapaxes(1,2)
        seq_index=raw.index[window-1:]
        good=seq_index[np.isfinite(arr).all(axis=(1,2))]
        x=x.loc[x.index.intersection(good)]
        y=y.loc[x.index]
        sequence=arr[seq_index.get_indexer(x.index)]
    n=len(x)
    report=[]
    factories={
        'prior':lambda:DummyClassifier(strategy='prior'),
        'logistic':lambda:make_pipeline(StandardScaler(),LogisticRegression()),
        'random forest':lambda:RandomForestClassifier(n_estimators=150,min_samples_leaf=12,n_jobs=2,random_state=42),
        'gradient boosting':lambda:HistGradientBoostingClassifier(max_iter=100,max_leaf_nodes=9,random_state=42),
    }
    if suite=='xgboost':
        from xgboost import XGBClassifier
        factories['XGBoost']=lambda:XGBClassifier(n_estimators=120,max_depth=3,learning_rate=.05,
                                                  n_jobs=2,random_state=42,tree_method='hist')
    if suite=='deep':
        from .deep import SequenceClassifier
        for architecture in ('LSTM','GRU','Transformer'):
            factories[architecture]=lambda a=architecture:SequenceClassifier(a)
    for train,cal,end in [(int(n*.5),int(n*.65),int(n*.82)),(int(n*.65),int(n*.82),n)]:
        if any(y.iloc[s].nunique()<2 for s in (slice(0,train-horizon),slice(train,cal-horizon))):
            raise ValueError('Training and calibration each require both outcome classes')
        prediction={}
        stats={}
        test=y.iloc[cal:end]
        with threadpool_limits(limits=2):
            for name,factory in factories.items():
                is_sequence=name in {'LSTM','GRU','Transformer'}
                inputs=sequence if is_sequence else x.to_numpy()
                model=factory().fit(inputs[:train-horizon],y.iloc[:train-horizon])
                calibrated=CalibratedClassifierCV(FrozenEstimator(model),method='sigmoid')
                calibration=inputs[train:cal-horizon]
                testing=inputs[cal:end]
                if is_sequence:
                    scores=model.decision_function(calibration).reshape(-1,1)
                    scaler=LogisticRegression().fit(scores,y.iloc[train:cal-horizon])
                    prediction[name]=scaler.predict_proba(model.decision_function(testing).reshape(-1,1))[:,1]
                else:
                    calibrated.fit(calibration,y.iloc[train:cal-horizon])
                    prediction[name]=calibrated.predict_proba(testing)[:,1]
        prediction['ensemble']=np.mean([v for k,v in prediction.items() if k!='prior'],axis=0)
        for name,p in prediction.items():
            confident=(p>=.65)|(p<=.35)
            bins=[]
            for lower in np.arange(0,1,.2):
                mask=(p>=lower)&(p<=1 if lower>.79 else p<lower+.2)
                if mask.any():
                    bins.append(dict(count=int(mask.sum()),predicted=float(p[mask].mean()),
                                     realized=float(test[mask].mean())))
            stats[name]=dict(brier=float(brier_score_loss(test,p)),log_loss=float(log_loss(test,p,labels=[0,1])),
                             auc=float(roc_auc_score(test,p)) if test.nunique()==2 else None,
                             coverage=float(confident.mean()),hold=int((~confident).sum()),reliability=bins,
                             research_prob_up=float(p[-1]))
        report.append(dict(train_end=x.index[train-horizon-1].isoformat(),calibration_end=x.index[cal-horizon-1].isoformat(),
                           test_start=x.index[cal].isoformat(),test_end=x.index[end-1].isoformat(),scores=stats))
    drift={k:float(v['brier']-report[0]['scores'][k]['brier']) for k,v in report[1]['scores'].items()}
    return dict(horizon_bars=horizon,suite=suite,folds=report,brier_change=drift,
                unusual_volatility=bool(f.volatility.iloc[-1]>f.volatility.quantile(.95)),
                review='Compare calibration and Brier scores with the class-prior benchmark before considering deployment.')
