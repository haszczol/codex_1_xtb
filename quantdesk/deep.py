"""Optional local sequence classifiers for research folds."""
import numpy as np
from sklearn.base import BaseEstimator, ClassifierMixin

class SequenceClassifier(ClassifierMixin, BaseEstimator):
    def __init__(self, architecture='GRU', width=32, epochs=12):
        self.architecture=architecture
        self.width=width
        self.epochs=epochs

    def fit(self,x,y):
        import torch
        from torch import nn
        torch.manual_seed(42)
        torch.set_num_threads(2)
        self.device_='cuda' if torch.cuda.is_available() else 'cpu'
        self.classes_=np.array([0,1])
        self.mean_=x.mean(axis=(0,1),keepdims=True)
        self.std_=x.std(axis=(0,1),keepdims=True).clip(1e-8)
        data=self.tensor((x-self.mean_)/self.std_)
        targets=self.tensor(np.asarray(y))
        architecture,width=self.architecture,self.width

        class Network(nn.Module):
            def __init__(self, columns, steps):
                super().__init__()
                self.projection=nn.Linear(columns,width)
                self.position=nn.Parameter(torch.zeros(steps,width)) if architecture=='Transformer' else None
                if architecture=='Transformer':
                    layer=nn.TransformerEncoderLayer(width,4,dim_feedforward=width*2,
                                                     dropout=.1,batch_first=True)
                    self.temporal=nn.TransformerEncoder(layer,2)
                else:
                    self.temporal={'LSTM':nn.LSTM,'GRU':nn.GRU}[architecture](width,width,batch_first=True)
                self.head=nn.Linear(width,1)

            def forward(self, x):
                projected=self.projection(x)
                if self.position is not None:
                    encoded=self.temporal(projected+self.position)
                else:
                    encoded,_=self.temporal(projected)
                return self.head(encoded[:,-1]).squeeze(-1)

        self.network_=Network(x.shape[2],x.shape[1]).to(self.device_)
        optim=torch.optim.AdamW(self.network_.parameters(),lr=.002)
        criterion=nn.BCEWithLogitsLoss()
        for _ in range(self.epochs):
            for indices in torch.randperm(len(data),device=self.device_).split(64):
                optim.zero_grad(set_to_none=True)
                loss=criterion(self.network_(data[indices]),targets[indices])
                loss.backward()
                nn.utils.clip_grad_norm_(self.network_.parameters(),1)
                optim.step()
        return self

    def tensor(self,x):
        import torch
        return torch.as_tensor(x,dtype=torch.float32,device=self.device_)

    def predict_proba(self,x):
        import torch
        self.network_.eval()
        with torch.inference_mode():
            data=self.tensor((x-self.mean_)/self.std_)
            p=torch.cat([self.network_(chunk).sigmoid() for chunk in data.split(128)]).cpu().numpy()
        return np.column_stack([1-p,p])

    def decision_function(self, x):
        p=self.predict_proba(x)[:,1].clip(1e-6,1-1e-6)
        return np.log(p/(1-p))
