"""按原检验族重算均值差的 Bonferroni 同时区间。simultaneous.json 额外报告整族覆盖下界、区间和是否跨零，保留既有校正 p 和单项区间。"""
def run(cfg,out,r):
 if r['tests']:from scipy.stats import t as student
 ans=[]
 for j,t in enumerate(r['tests']):
  if t.get('method') not in ('welch','student','paired') or t.get('status')!='estimated' or not t.get('se') or not t.get('df'):continue
  m=t['family_size'];alpha=t['alpha'];q=float(student.isf(alpha/(2*m),t['df']))
  lo=t['effect']-q*t['se'];hi=t['effect']+q*t['se']
  ans.append(dict(test=j,unit=t['effect_unit'],family=t['family'],size=m,nominal_family_coverage=1-alpha,individual_coverage=1-alpha/m,lower=lo,upper=hi,contains_zero=lo<=0<=hi,method='Bonferroni t intervals; no change to primary inference'))
 return ans
