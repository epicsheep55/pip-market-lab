"""Proof index for public decision experiments. No packet parsing or network."""
from pathlib import Path
from datetime import datetime,timezone
from hashlib import sha256
import json
HERE=Path(__file__).resolve().parent
BASE=HERE.parent
ROOT=BASE.parents[1]
FILES=[
('Vote versus peer',BASE/'comparison/seal.json','25ab6d9a50092c9f7d9ba5ad8c81d49f44d71463cc20d8a72f82e18b26757182'),
('Vote interpretation',BASE/'comparison/explanation-code.json','208a58c8fe20155dbd9a46431d7b2aa4c5fb8b1ab02f5de6e1aac2f83e5b1c91'),
('One tick data',BASE/'tick/capture-lock.json','34ffc6403a8a6903d66edf091cd3d9cc25b53a38e9296e8370787f157658e533'),
('One tick price change',BASE/'tick/analysis-lock.json','5db183895b09538889b94c4e2e0764230d1ee70574f01e873373af7ea1dcfd86'),
('One tick validation',BASE/'tick/evidence-lock.json','107a0d8424ff29cb3111953d608fa6d4c99b26a115127f81f15d298b6bb7defa'),
('Timing',BASE/'tick/timing-lock.json','7e522319349b5ceaa15490449c1e9bd20b8d03f1307ca0c324697466290ff4dc'),
('Price breakdown',BASE/'tick/attribution-lock.json','c9e5c891b70785a97fd39db50186e9b452b15cecbb067ebea684c27e7e2d19a8'),
('Timing validation',BASE/'tick/timing-reference-lock.json','3d74f1bd379c2193bf73c6ebf6a52cbafbfd6055e6ac488afc2053706ba7b3e8'),
('Repeat selection',BASE/'repeats/sealed.json','f3c8909a8ab3e9084a668f41f1aeeb8f71d4cde2212eef0678fa491e65ddd5d6'),
('Next day',ROOT/'pip-market-qa/tomorrow-lock.json','4adad32c548605870b61f83fb3a0129f5c80955ebbdff0b656d3a56a59dc5dcf'),
('Two public Solana windows',ROOT/'pip-forward-lab/locked.json','6fa3a42c27d85102f116b4d10eab45aa34f10830a88892226ef3111eb1cb4578'),
('Paired decision window',ROOT/'pip-forward-lab/paired_lock.json','d7eafa977e93b1a802ec9d262c04903d4aa57eea61e0183a98dccb18da62210a'),
('Market comparison',ROOT/'pip-forward-lab/bench_lock.json','1dde02373a3e8966a5373f4ce44667d05c55022d2910b5e227a5363d3d6191ee')]
def audit():
    for label,p,code in FILES:
        if p.resolve()!=p or sha256(p.read_bytes()).hexdigest()!=code:
            raise ValueError('Evidence change for '+label)
    return len(FILES)
if __name__=='__main__':print('Verified',audit(),'research records.')
