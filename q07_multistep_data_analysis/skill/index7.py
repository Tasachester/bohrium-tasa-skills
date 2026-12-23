"""多分组复核。按分组键组合建一轮索引，保留原始行序，仍逐组核对分母与统计量。简报补充真实筛选分母、配对损失及检验范围。"""
from collections import defaultdict
def indexer(rows):
 groups={};last=None
 def find(group):
  nonlocal last
  fields=tuple(group)
  if last!=fields:
   groups.clear();last=fields
   if fields:
    table=defaultdict(list)
    for row in rows:table[tuple(row[k] for k in fields)].append(row)
    groups[fields]=table
  if not fields:return rows
  return groups[fields][tuple(group.values())]
 return find
