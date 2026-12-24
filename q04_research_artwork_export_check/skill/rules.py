"""Normalize input field names, preserve the exact brief, and compare physical quantities."""
import json,math,re
from pathlib import Path

def key(x):
    return re.sub('[^a-z0-9]+','_',re.sub('([a-z0-9])([A-Z])',r'\1_\2',str(x)).lower()).strip('_')

def num(x):
    if type(x) not in (int,float):
        m=re.fullmatch(r'\s*(\d+(?:\.\d*)?|\.\d+)\s*(?:mm|cm|pt|dpi|ppi|in|inch|inches|px|kb|mb|mib|bytes?)?\s*',str(x),re.I)
        if not m:raise ValueError("expected numeric requirement: "+str(x))
        x=float(m[1])
    if not math.isfinite(x):raise ValueError("nonfinite requirement")
    return float(x)
def boolean(x):
    if key(x) in ("true","yes","on","required","embed","embedded","preserve","allowed","allow","1","keep"):return True
    if key(x) in ("false","no","off","forbidden","forbid","none","opaque","flatten","flattened","disallow","prohibited","0","no_alpha","not_allowed"):return False
    raise ValueError("ambiguous boolean "+str(x))
def color(x):
    s=key(x)
    return {"l":"GRAY","grey":"GRAY","grayscale":"GRAY","greyscale":"GRAY","gray":"GRAY","gray8":"GRAY","8_bit_grayscale":"GRAY","srgb":"RGB","device_rgb":"RGB","devicergb":"RGB","devicecmyk":"CMYK","devicegray":"GRAY","1":"1","bitmap":"1","bilevel":"1","monochrome":"1","black_and_white":"1"}.get(s,s.upper())
def codec(x):
    s=key(x).removeprefix("tiff_")
    return {"none":"raw","uncompressed":"raw","no_compression":"raw","adobe_deflate":"deflate","zip":"deflate","zlib":"deflate","pack_bits":"packbits","ccitt_group_4":"group4","ccitt_g4":"group4","ccitt_group4":"group4","group_4":"group4"}.get(s,s)

aliases={}
def names(canonical,more):
    for s in [canonical,*more.split()]:aliases[s]=canonical
names("file_name","filename output_filename output_file_name output_file target_filename")
names("format","file_format file_type output_format target_format")
names("dpi","resolution_dpi target_dpi resolution ppi raster_dpi rasterization_dpi export_dpi")
names("min_dpi","min_resolution_dpi minimum_dpi minimum_resolution_dpi min_effective_dpi")
names("min_image_dpi","min_raster_dpi min_embedded_dpi min_embedded_image_dpi min_raster_resolution_dpi min_image_resolution_dpi min_image_ppi min_raster_ppi embedded_image_min_dpi raster_min_dpi")
names("color_mode","mode color_space colorspace colour_space colour_mode color_model color colorspace_name colourspace target_color_mode image_mode")
names("compression","tiff_compression compression_type compression_method")
names("min_line_width_pt","minimum_linewidth_pt minimum_line_width_pt min_stroke_pt min_stroke_width_pt min_linewidth_pt line_width_min_pt min_linewidth min_line_width line_width_pt minimum_line_weight_pt min_line_pt")
names("min_font_size_pt","minimum_font_size_pt min_text_size_pt min_font_pt min_fontsize_pt min_font_size font_size_min_pt")
names("font_family","font_name required_font_family font_families allowed_fonts allowed_font_families")
names("embed_fonts","font_embedding fonts_embedded embedded_fonts require_font_embedding require_embedded_fonts embed_all_fonts fonts_must_be_embedded all_fonts_embedded require_fonts_embedded")
names("allow_type3","allow_type3_fonts allow_type_3_fonts type3_allowed type3_fonts_allowed")
names("forbid_type3","forbid_type3_fonts no_type3 no_type3_fonts forbid_type_3_fonts disallow_type3_fonts")
names("font_type","pdf_fonttype ps_fonttype fonttype pdf_font_type ps_font_type")
names("require_vector","vector preserve_vector vector_required require_vector_content preserve_vectors keep_vector require_vector_paths require_vector_elements vector_content require_vector_graphics")
names("vector_only","no_raster no_raster_images forbid_raster_images disallow_raster forbid_raster")
names("allow_raster","allow_raster_images raster_allowed allow_embedded_images")
names("allow_transparency","allow_alpha alpha_allowed transparency_allowed allow_transparent")
names("no_transparency","forbid_transparency forbid_alpha no_alpha disallow_transparency opaque")
names("flatten_transparency","flatten_alpha flatten require_flattened_transparency")
names("transparency","alpha transparent transparency_policy transparency_handling")
names("max_file_size_bytes","max_bytes max_size_bytes file_size_limit_bytes file_size_max_bytes max_file_bytes")
names("max_file_size_mb","max_mb max_size_mb file_size_limit_mb file_size_max_mb max_file_mb max_filesize_mb")
names("max_file_size_kb","max_size_kb max_kb file_size_limit_kb")
names("max_file_size_mib","max_mib")
names("width_mm","target_width_mm physical_width_mm final_width_mm page_width_mm figure_width_mm")
names("height_mm","target_height_mm physical_height_mm final_height_mm page_height_mm figure_height_mm")
names("width_px","pixel_width width_pixels")
names("height_px","pixel_height height_pixels")
names("tolerance_mm","size_tolerance_mm dimension_tolerance_mm physical_size_tolerance_mm")
names("dpi_tolerance","tolerance_dpi")
names("bits_per_sample","bit_depth bit_depth_per_channel bits_per_channel")
names("min_margin_mm","safe_margin_mm margin_mm padding_mm")
names("background","background_color facecolor")
names("single_page","single_page_only")
names("page_count","pages")
names("text_searchable","require_text searchable_text preserve_text editable_text require_searchable_text")
names("required_text","required_labels expected_labels required_texts must_include_text")
names("min_vector_paths","min_vector_elements min_paths")
names("max_raster_images","max_images")
names("icc_profile","icc_profile_path")
for src,canonical in {
    "output_name":"file_name","resolution_ppi":"dpi","required_dpi":"dpi","vector_graphics":"require_vector",
    "keep_vectors":"require_vector","must_be_vector":"require_vector","preserve_vector_graphics":"require_vector",
    "must_preserve_vectors":"require_vector","vector_content_required":"require_vector","require_vector_objects":"require_vector",
    "allow_type_3":"allow_type3","no_type_3_fonts":"forbid_type3","no_type_3":"forbid_type3",
    "embed_all":"embed_fonts","embedded":"embed_fonts","embedding_required":"embed_fonts","require_embedded":"embed_fonts",
    "embed":"embed_fonts","min_size_pt":"min_font_size_pt","font_size_pt_min":"min_font_size_pt",
    "line_width_pt_min":"min_line_width_pt","linewidth_min_pt":"min_line_width_pt","min_width_pt":"min_line_width_pt",
    "stroke_width_min_pt":"min_line_width_pt","min_stroke_width":"min_line_width_pt",
    "file_size_mb_max":"max_file_size_mb","size_limit_mb":"max_file_size_mb",
    "max_filesize_bytes":"max_file_size_bytes","file_size_max_mb":"max_file_size_mb",
    "max_size_bytes":"max_file_size_bytes","min_embedded_raster_dpi":"min_image_dpi",
    "no_transparent_background":"no_transparency","transparency_flattened":"flatten_transparency",
    "transparent_background":"transparency","flatten_transparency_required":"flatten_transparency",
    "alpha_channel_allowed":"allow_transparency","preserve_text_as_text":"text_searchable",
    "text_as_text":"text_searchable","page_size_tolerance_mm":"tolerance_mm",
    "min_padding_mm":"min_margin_mm","min_edge_margin_mm":"min_margin_mm"}.items():
    aliases[src]=canonical
for axis in ("width","height"):
    for suffix in ("in","inches","inch","pt","cm"):
        names(axis+"_"+suffix,"")
def read(path):
    def nodup(pairs):
        d={}
        for k,v in pairs:
            if k in d:raise ValueError("duplicate JSON key "+k)
            d[k]=v
        return d
    return json.loads(Path(path).read_text(encoding="utf-8-sig"),object_pairs_hook=nodup,
        parse_constant=lambda s: (_ for _ in ()).throw(ValueError(s)))

class Rules:
    def __init__(self,raw):
        self.raw=raw; self.values={};self.original={};self.unknown={};self.defaults=[]
        def put(k,v,src):
            if k in self.values and self.values[k]!=v:raise ValueError("conflicting "+k)
            self.values[k]=v;self.original[k]=src
        def walk(d,prefix=""):
            unit=key(d.get("unit",d.get("units","mm")))
            for name,value in d.items():
                s=key(name);src=prefix+name
                if s in ("case_id","id","description","notes","title","version","schema_version","unit","units","plot_script","script","output_contract","comment","comments","instructions"):continue
                if prefix and s in ("mode","allowed","required","type","policy","min_pt","family","min_dpi"):
                    parent=key(prefix.split(".")[-2])
                    if parent in ("fonts","font","font_embedding"):
                        s={"type":"font_type","family":"font_family","required":"embed_fonts","min_pt":"min_font_size_pt"}.get(s,s)
                    elif parent in ("transparency","alpha"):s={"allowed":"allow_transparency","policy":"transparency","mode":"transparency"}.get(s,s)
                    elif parent in ("line","lines","line_width","linewidth","strokes") and s=="min_pt":s="min_line_width_pt"
                    elif parent in ("images","raster_images","embedded_images") and s=="min_dpi":s="min_image_dpi"
                    elif parent in ("vector","vectors") and s=="required":s="require_vector"
                if isinstance(value,dict):
                    if "required" in value and not isinstance(value["required"],bool):value=value["required"]
                    elif "value" in value:
                        if s in ("width","height"):s+="_"+key(value.get("unit",unit))
                        value=value["value"]
                    else:
                        walk(value,src+".");continue
                if s in ("size_mm","dimensions_mm","figure_size_mm","physical_size_mm","page_size_mm","size_inches","size_px","pixel_dimensions","size_in") and isinstance(value,list) and len(value)==2:
                    suffix="px" if s in ("size_px","pixel_dimensions") else s.split("_")[-1]
                    for axis,v in zip(("width","height"),value):put(axis+"_"+suffix,v,src)
                    continue
                if s in ("width","height"):
                    u=re.search(r'(mm|pt|cm|in(?:ch(?:es)?)?|px)$',str(value),re.I)
                    suffix=u[1].lower() if u else ("px" if prefix.endswith("_px.") else unit)
                    s+="_"+suffix
                if s=="font":s="font_family"
                if s=="compression" and value is None:value="none"
                if s in ("font_embedding","embed_fonts") and key(value) in ("must_embed","all","subset","full","embed_all","subset_allowed","must_be_embedded"):value=True
                if s in ("font_embedding","embed_fonts") and key(value) in ("type42","truetype","type_42","42"):
                    put("font_type",value,src);value=True
                if s in ("transparency","transparency_policy","transparency_handling"):
                    if key(value) in ("allowed","allow","optional"):s="allow_transparency";value=True
                    if key(value) in ("flatten_on_white","flatten_to_white","flatten_white","remove","disallowed","no_transparency"):value=False
                if s not in aliases or value is None:
                    if value is not None:self.unknown[src]=value
                    continue
                put(aliases[s],value,src)
        walk(raw)
        d=self.values
        self.name=str(d["file_name"])
        if self.name in ("",".","..","preflight.json","result.json") or re.search(r'[/\\:\x00]',self.name):
            raise ValueError("file_name must be a single file name")
        def fmt(x):
            name=str(x).upper().strip().lstrip(".")
            return "TIFF" if name=="TIF" else name
        self.format=fmt(d.get("format",Path(self.name).suffix))
        if self.format not in ("TIFF","PDF","EPS") or self.format!=fmt(Path(self.name).suffix):raise ValueError("format/extension mismatch")
        self.tiff=self.format=="TIFF";self.eps=self.format=="EPS"
        self.dpi=num(d.get("dpi",max(300,num(d.get("min_image_dpi",0)),num(d.get("min_dpi",0)))))
        if not 0<self.dpi<=9600:raise ValueError("invalid resolution")
        self.mode=color(d.get("color_mode","RGB"))
        if self.mode not in ("GRAY","RGB","RGBA","CMYK","1"):raise ValueError("unknown color mode "+self.mode)
        self.comp=codec(d.get("compression","lzw"))
        self.lw=num(d.get("min_line_width_pt",0))
        self.fs=num(d.get("min_font_size_pt",0))
        self.margin=num(d.get("min_margin_mm",0))
        self.alpha=False;self.alpha_required=False
        if "transparency" in d:
            self.alpha_required=self.alpha=boolean(d["transparency"])
        if "allow_transparency" in d:
            if not boolean(d["allow_transparency"]) and self.alpha_required:raise ValueError("incompatible transparency rules")
            self.alpha=boolean(d["allow_transparency"])
        if self.eps or boolean(d.get("no_transparency",False)) or boolean(d.get("flatten_transparency",False)):
            if self.alpha_required:raise ValueError("required live alpha conflicts with output rules")
            self.alpha=False
        self.families=d.get("font_family",[])
        if isinstance(self.families,str):self.families=[self.families]
        self.mm=[]
        for axis in ("width","height"):
            lengths=[num(d[axis+"_"+unit])*scale for unit,scale in dict(mm=1,cm=10,pt=25.4/72,inch=25.4,inches=25.4,**{"in":25.4}).items() if axis+"_"+unit in d]
            if not lengths and axis+"_px" in d:lengths=[num(d[axis+"_px"])*25.4/self.dpi]
            if lengths and (min(lengths)<=0 or max(lengths)-min(lengths)>.01):raise ValueError("inconsistent "+axis)
            self.mm.append(lengths[0] if lengths else None)
    def dimensions(self,orig):
        w,h=self.mm
        if not w and not h:w,h=[float(k)*25.4 for k in orig]
        if not w:w=h*orig[0]/orig[1]
        if not h:h=w*orig[1]/orig[0]
        self.mm=[w,h]
        self.px=[int(num(self.values.get(k+"_px",math.floor(v/25.4*self.dpi+.5)))) for k,v in zip(("width","height"),self.mm)]
        if min(w,h)<1 or max(w,h)>3000 or self.tiff and (min(self.px)<1 or math.prod(self.px)>140000000):
            raise ValueError("dimensions outside safe rendering budget")
        if self.tiff:return [(v+.001)/self.dpi for v in self.px]
        return [v/25.4 for v in self.mm]
