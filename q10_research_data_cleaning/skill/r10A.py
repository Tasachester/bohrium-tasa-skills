"""冗余单位。数值规则 inline_units 为工单授权的后缀到字典单位的映射，如 {"mg":"mg"}，须同时填 basis。仅在独立单位列一致时剥离后缀，冲突或未授权写法不猜测，保留原始值以供追查。"""
import re
def split(value,rule,unit):
 aliases=rule.get('inline_units')
 if not aliases:return value,False
 if not isinstance(aliases,dict) or not rule.get('basis') or not rule.get('unit_column'):raise ValueError('inline_units needs declared evidence and unit column')
 for label in sorted(aliases,key=len,reverse=True):
  if not label or not isinstance(aliases[label],str) or not aliases[label]:raise ValueError('invalid inline unit')
  if not value.endswith(label):continue
  stem=value[:-len(label)].strip()
  if not re.fullmatch(r'[<>≤≥]?[=]?\s*[+−\-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][+\-]?\d+)?',stem):continue
  if aliases[label]!=unit:return value,True
  return stem,False
 return value,False
