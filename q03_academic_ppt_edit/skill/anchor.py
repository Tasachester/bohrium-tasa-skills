"""Resolve an explicit on-slide search to stable native addresses before checking permissions."""
from copy import deepcopy
import media,template

def cells(table,op):
    for field in ("row","col"):
        value=op.get(field,"find")
        if value!="find" and (type(value)!=int or value<1):
            raise ValueError(f"{field} needs a positive one-based index or find")
    for r,row in enumerate(table.rows,1):
        if op.get("row","find") not in (r,"find"):continue
        if "row_label" in op and row.cells[0].text!=op["row_label"]:continue
        for c,cell in enumerate(row.cells,1):
            if cell.is_spanned or op.get("col","find") not in (c,"find"):continue
            if "column_label" in op and table.cell(0,c-1).text!=op["column_label"]:continue
            if op["old"] in cell.text:
                yield dict(row=r,col=c)

def resolve(request,root):
    """No edits here. Locate all targets on the pinned original, never across slides."""
    import revision,edit
    ops=request.get("edits",[])
    if not any(op.get("shape")=="find" for op in ops):return request
    source=media.source(root,request["starter"])
    if media.digest(source)!=request.get("starter_sha256"):
        raise ValueError("anchor needs a matching starter_sha256")
    pages=edit._pages(template.open_deck(source))
    result=deepcopy(request)
    for i,op in enumerate(result["edits"],1):
        if op.get("shape")!="find":continue
        n=op["page"]
        if type(n)!=int or not 1<=n<=len(pages):raise ValueError("anchor page outside starter")
        if not isinstance(op.get("old"),str) or not op["old"].strip():
            raise ValueError("anchor needs non-empty exact old text")
        action=op["op"]
        if action not in ("text","cell"):raise ValueError("find supports only text or cell")
        if action=="text" and any(k in op for k in ("row","col","row_label","column_label")):
            raise ValueError("row/column selectors require cell")
        hits=[]
        for item in revision.flatten(pages[n-1].shapes):
            if "shape_name" in op and item.name!=op["shape_name"]:continue
            if action=="text" and item.has_text_frame and op["old"] in item.text:
                hits.append(dict(shape=item.shape_id))
            if action=="cell" and item.has_table:
                hits.extend(dict(shape=item.shape_id,**cell) for cell in cells(item.table,op))
        if len(hits)!=1:
            raise ValueError(f"edit {i}, page {n}: anchor matched {len(hits)} fields. "
                             f"Check the original, use a longer excerpt, shape_name, explicit ID or row/column. {hits[:6]}")
        op.update(hits[0])
        op["located_by"]="original text on pinned page"
    return result
