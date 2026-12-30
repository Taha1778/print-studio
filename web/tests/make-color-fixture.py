"""Small valid two-color 3MF used only by isolated browser checks."""
import sys, zipfile
vertices=[(-10,-10,-10),(10,-10,-10),(10,10,-10),(-10,10,-10),(-10,-10,10),(10,-10,10),(10,10,10),(-10,10,10)]
faces=[(0,2,1),(0,3,2),(4,5,6),(4,6,7),(0,1,5),(0,5,4),(1,2,6),(1,6,5),(2,3,7),(2,7,6),(3,0,4),(3,4,7)]
v=''.join(f'<vertex x="{x}" y="{y}" z="{z}"/>' for x,y,z in vertices)
t=''.join(f'<triangle v1="{a}" v2="{b}" v3="{c}" pid="2" p1="{i//6}"/>' for i,(a,b,c) in enumerate(faces))
model=f'<model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" unit="millimeter"><resources><basematerials id="2"><base name="red" displaycolor="#FF0000"/><base name="blue" displaycolor="#0000FF"/></basematerials><object id="1" type="model"><mesh><vertices>{v}</vertices><triangles>{t}</triangles></mesh></object></resources><build><item objectid="1"/></build></model>'
with zipfile.ZipFile(sys.argv[1],'w',compression=zipfile.ZIP_DEFLATED) as archive:
 archive.writestr('3D/3dmodel.model',model)
 archive.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
 archive.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
