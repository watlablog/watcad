"""Sketcher interaction controller and transient, in-canvas annotations/input."""

from copy import deepcopy
import math

import numpy as np
from PySide6.QtCore import QObject, QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QDoubleSpinBox, QFormLayout, QFrame, QPushButton, QWidget

from .cadview import to_world
from . import sketch as sk
from .worker import SketchProcess

CONSTRAINTS = {
    "coincident": "Coincidence", "horizontal": "Horizontal", "vertical": "Vertical",
    "parallel": "Parallel", "perpendicular": "Perpendicular", "concentric": "Concentricity",
    "tangent": "Tangency", "equal": "Equal Length / Radius", "symmetry": "Symmetry", "fix": "Fix / Unfix",
}
DIMENSIONS = {"dimension":"Dimension", "length":"Length", "distance":"Distance", "dx":"Horizontal Distance",
              "dy":"Vertical Distance", "angle":"Angle", "radius":"Radius", "diameter":"Diameter"}
SYMBOLS = {"coincident":"●", "horizontal":"H", "vertical":"V", "parallel":"∥", "perpendicular":"⊥",
           "concentric":"◎", "tangent":"T", "equal":"=", "symmetry":"≡", "fix":"F"}


class NumericInput(QFrame):
    """A child of the canvas, only visible during one numerical interaction."""
    def __init__(self, editor, fields, callback, title="Numeric Input"):
        super().__init__(editor.view)
        self.setObjectName("SketchNumericInput")
        self.editor, self.callback = editor, callback
        self.setStyleSheet("QFrame#SketchNumericInput { background: #e2e6ec; border: 1px solid #8194aa; }"
                           "QLabel { color: #203650; } QDoubleSpinBox { background: white; color: #203650; }")
        layout = QFormLayout(self)
        self.fields = {}
        for name,value in fields:
            box=QDoubleSpinBox(self)
            box.setDecimals(6); box.setRange(-1e6,1e6); box.setValue(value)
            box.setKeyboardTracking(False)
            box.setObjectName(name)
            self.fields[name]=box; layout.addRow(name,box)
            box.lineEdit().returnPressed.connect(self.accept)
        button=QPushButton("Apply",self); button.clicked.connect(self.accept)
        layout.addRow(title,button)
        self.adjustSize()
        xy=editor.screen(editor.hover or [0,0])
        self.move(max(4,min(int(xy[0])+18,editor.view.width()-self.width()-8)),
                  max(4,min(int(xy[1])+16,editor.view.height()-self.height()-8)))
        self.show(); self.raise_()
        first=next(iter(self.fields.values()))
        first.setFocus(); first.selectAll()

    def accept(self):
        for box in self.fields.values():
            box.interpretText()
        values={name:box.value() for name,box in self.fields.items()}
        self.editor.close_input()
        try:
            self.callback(values)
        except (ValueError, KeyError) as error:
            self.editor.show_error(str(error))


class Annotations(QWidget):
    def __init__(self, editor):
        super().__init__(editor.view)
        self.editor=editor
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setGeometry(editor.view.rect()); self.show()

    def paintEvent(self,event):
        editor=self.editor
        painter=QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font=painter.font(); font.setPointSize(10); painter.setFont(font)
        editor.label_hits=[]
        if not editor.show_constraints:
            return
        for c in editor.session.sketch["constraints"]:
            anchor=editor.constraint_anchor(c)
            label=np.array(c.get("label",anchor))+([0,0] if "label" in c else [3.,3.])
            end=editor.screen(label)
            selected=("c",c["id"]) in editor.selection
            color="#ffb24a" if selected else "#ff7878" if c["id"] in editor.problem else "#a6f0b4"
            painter.setPen(QPen(QColor(color),1))
            if "value" in c:
                text=f'{c["value"]:g}'
                text={"radius":"R ","diameter":"Ø ","angle":""}.get(c["kind"],"")+text+("°" if c["kind"] == "angle" else "")
                paths=editor.dimension_paths(c,label)
                for a,b in paths:
                    sa,sb=editor.screen(a),editor.screen(b)
                    painter.drawLine(QPointF(*sa),QPointF(*sb))
                # Dimension arrows retain a fixed screen size during zoom.
                if paths:
                    a,b=paths[-1]; sa,sb=editor.screen(a),editor.screen(b)
                    for p,q in ((sa,sb),(sb,sa)):
                        d=q-p; d/=max(np.linalg.norm(d),1e-9); n=np.array([-d[1],d[0]])
                        for sign in (-1,1):
                            painter.drawLine(QPointF(*p),QPointF(*(p+7*d+sign*3*n)))
            else:
                text=SYMBOLS[c["kind"]]
                # Separate symbols anchored on the same element.
                if "label" not in c:
                    end+=np.array([0,(c["id"]%4)*15])
            width=painter.fontMetrics().horizontalAdvance(text)+10
            rect=QRectF(end[0]-width/2,end[1]-12,width,22)
            painter.fillRect(rect,QColor(23,42,62,190))
            painter.drawText(rect,Qt.AlignmentFlag.AlignCenter,text)
            editor.label_hits.append((rect,c["id"]))
        if editor.snap_marker is not None:
            screen=editor.screen(editor.snap_marker)
            painter.setPen(QPen(QColor("#80e3ff"),2))
            painter.drawEllipse(QPointF(*screen),5,5)


class SketchEditor(QObject):
    """Owns interaction only; SketchSession owns definitions and undo history."""
    def __init__(self, sketch, window):
        super().__init__(window)
        self.window, self.view = window, window.viewport
        self.session=sk.SketchSession(sketch)
        self.tool="Select"; self.pending=[]; self.hover=None; self.snap_marker=None
        self.numeric_anchor=False; self.numeric_arc_start=False
        self.grid=True; self.auto=True; self.spacing=1.; self.construction=False; self.show_constraints=True
        self.drag_ref=None; self.drag_start=None; self.drag_before=None; self.drag_candidate=None
        self.drag_label=None; self.preview=None; self.problem=[]; self.label_hits=[]
        self.input=None; self.solving=False; self.closed=False
        self.preselection=None
        self.worker=SketchProcess()
        self.camera_time=0
        self.timer=QTimer(self); self.timer.timeout.connect(self.poll); self.timer.start(16)
        self.annotations=Annotations(self)
        self.draw()

    @property
    def sketch(self):
        return self.session.sketch

    @property
    def selection(self):
        return self.session.selection

    def screen(self, p):
        return np.array(self.view.qt_position(to_world(self.view.sketch_frame,[p])[0]))

    def poll(self):
        self.worker.poll()
        if not self.closed and self.view.camera.GetMTime() != self.camera_time:
            self.camera_time=self.view.camera.GetMTime()
            self.annotations.update()

    def close_input(self):
        if self.input is not None:
            widget,self.input=self.input,None
            widget.hide(); widget.deleteLater()
        self.view.setFocus()

    def shutdown(self):
        self.closed=True; self.timer.stop(); self.worker.close(); self.close_input()
        self.annotations.hide(); self.annotations.deleteLater()

    def show_error(self, text, identifiers=()):
        self.problem=list(identifiers)
        self.draw()
        self.window.statusBar().showMessage(text)

    def prompt(self):
        if self.solving:
            return "Solving sketch constraints…"
        counts={"horizontal":1,"vertical":1,"fix":1,"symmetry":3}
        if self.tool in CONSTRAINTS or self.tool in DIMENSIONS:
            required=counts.get(self.tool,1 if self.tool in ("dimension","length","radius","diameter") else 2)
            count=len([r for r in self.selection if r[0] != "c"])
            if self.tool == "symmetry" and count == 2:
                text="Select the symmetry axis."
            else:
                text=f"Select {'the first' if count == 0 else 'the second' if count == 1 else 'the next'} element for {CONSTRAINTS.get(self.tool,DIMENSIONS.get(self.tool))}. ({count}/{required})"
        else:
            text={"Select":"Select elements. Shift-click adds or removes a selection. Drag a point or dimension label.",
                  "point":"Click a point position. N: numeric input.",
                  "line":"Click the endpoint." if self.pending else "Click the first line point. N: numeric input.",
                  "rectangle":"Click the opposite corner. N: enter Width and Height." if self.pending else "Click the first corner. N: numeric input.",
                  "circle":"Click the radius point. N: enter Diameter." if self.pending else "Click the circle center. N: numeric input.",
                  "arc":("Click the arc center.","Click the arc start point.","Click the arc end point (counterclockwise).")[min(len(self.pending),2)],
                  "profile":"Click the next point. Click the start point to close; Enter ends the profile.",
                  "axis":"Click the second axis point." if self.pending else "Click the first axis point.",
                  "trim":"Hover over a segment to preview removal, then click to trim."}.get(self.tool,"")
        dof=self.session.result.dof
        return text+f"  |  {'Fully constrained' if dof == 0 else f'Under-constrained: {dof} DOF'}"

    def set_tool(self, tool):
        if self.solving:
            return
        self.close_input(); self.pending=[]; self.preview=None; self.drag_ref=None
        self.numeric_anchor=False; self.numeric_arc_start=False
        self.tool=tool
        self.selection[:]=[r for r in self.selection if r[0] != "c"] if tool in CONSTRAINTS or tool in DIMENSIONS else []
        self.draw()
        if tool in CONSTRAINTS or tool in DIMENSIONS:
            self.try_constraint()

    def draw(self, sketch=None):
        if self.closed or self.view.sketch_frame is None:
            return
        current=sketch or self.sketch
        pending=self.pending+([self.hover] if self.pending and self.hover is not None else [])
        if self.tool == "rectangle" and self.pending and self.hover is not None:
            a,b=self.pending[0],self.hover
            pending=[a,[b[0],a[1]],b,[a[0],b[1]],a]
        if self.tool == "circle" and self.pending and self.hover is not None:
            a=self.pending[0]; r=np.linalg.norm(np.subtract(self.hover,a))
            pending=sk.samples({"kind":"circle","center":a,"radius":r})
        if self.tool == "arc" and len(self.pending)==2 and self.hover is not None:
            center,start=map(np.array,self.pending); delta=start-center
            a=math.atan2(delta[1],delta[0]); d=np.subtract(self.hover,center)
            b=(math.atan2(d[1],d[0])-a)%sk.TAU+a
            pending=sk.samples({"kind":"arc","center":center,"radius":np.linalg.norm(delta),"start":a,"end":b})
        colors={e["id"]:("#ffffff" if e["id"] in self.session.result.free else "#82e99c") for e in current["entities"]}
        for e in current["entities"]:
            if e.get("construction"):
                colors[e["id"]]="#79c9e9"
            if ("e",e["id"]) in self.selection:
                colors[e["id"]]="#ffb24a"
            elif ("e",e["id"]) == self.preselection:
                colors[e["id"]]="#80e3ff"
            if e["id"] in self.problem:
                colors[e["id"]]="#ff7878"
        self.view.draw_sketch(self.view.sketch_frame,sk.materialize(current),None,pending=pending,
                              spacing=self.spacing if self.grid else None,colors=colors)
        handles=[]; selected=[]
        for e in current["entities"]:
            for ref in sk.endpoints(current,("e",e["id"])):
                handles.append(sk.position(current,ref))
                if ref in self.selection:
                    selected.append(sk.position(current,ref))
        self.view.sketch_points(handles,"#eaf0f8",6)
        self.view.sketch_points(selected,"#ffb24a",10)
        highlighted=set()
        for c in current["constraints"]:
            if ("c",c["id"]) in self.selection or ("c",c["id"]) == self.preselection or c["id"] in self.problem:
                highlighted.update(r[1] for r in c["refs"] if r[0] == "e")
                for r in c["refs"]:
                    if sk.is_point(current,r):
                        self.view.sketch_points([sk.position(current,r)],"#ffb24a",10)
        for identifier in highlighted:
            self.view.polyline(to_world(self.view.sketch_frame,sk.samples(sk.curve(current,("e",identifier)))),"#ffb24a",4)
        if self.preview is not None:
            self.view.polyline(to_world(self.view.sketch_frame,sk.samples(self.preview)),"#ff6060",5)
        self.annotations.setGeometry(self.view.rect()); self.annotations.raise_(); self.annotations.update()
        if self.input:
            self.input.raise_()
        self.view.redraw()
        self.window.selection_label.setText(f"{len(self.selection)} selected")
        self.window.statusBar().showMessage(self.prompt())

    def hit(self, xy, include_labels=True):
        cursor=self.screen(xy)
        if include_labels:
            for rect,identifier in reversed(self.label_hits):
                if rect.contains(QPointF(*cursor)):
                    return ("c",identifier)
        candidates=[(np.linalg.norm(cursor-self.screen([0,0])),sk.ORIGIN)]
        for e in self.sketch["entities"]:
            refs=sk.endpoints(self.sketch,("e",e["id"]))
            if e["kind"] == "arc":
                refs+=[("p",e["center"])]
            for ref in refs:
                candidates.append((np.linalg.norm(cursor-self.screen(sk.position(self.sketch,ref))),ref))
        if candidates:
            distance,ref=min(candidates,key=lambda x:x[0])
            if distance<8:
                return ref
        for e in reversed(sk.materialize(self.sketch)):
            points=[self.screen(p) for p in sk.samples(e)]
            for a,b in zip(points,points[1:]):
                d=b-a; t=np.clip(np.dot(cursor-a,d)/max(np.dot(d,d),1e-12),0,1)
                if np.linalg.norm(cursor-a-t*d)<7:
                    return ("e",e["id"])
        # Datum axes are available for symmetry/angle/position constraints.
        if self.tool in CONSTRAINTS or self.tool in DIMENSIONS:
            if abs(self.screen([xy[0],0])[1]-cursor[1])<5:
                return sk.H_AXIS
            if abs(self.screen([0,xy[1]])[0]-cursor[0])<5:
                return sk.V_AXIS
        return None

    def snapped(self, xy):
        self.snap_marker=None
        p=np.array(xy,dtype=float)
        cursor=self.screen(p)
        targets=[np.zeros(2)]+[sk.position(self.sketch,("p",key)) for key in self.sketch["points"]]+self.pending[:1]
        for e in self.sketch["entities"]:
            targets += [sk.position(self.sketch,ref) for ref in sk.endpoints(self.sketch,("e",e["id"]))]
        closest=min(targets,key=lambda q:np.linalg.norm(cursor-self.screen(q)))
        if self.auto and np.linalg.norm(cursor-self.screen(closest))<8:
            p=np.array(closest); self.snap_marker=p
        elif self.grid:
            p=np.round(p/self.spacing)*self.spacing
        if self.auto and self.pending and self.tool in ("line","profile","axis"):
            start=np.array(self.pending[-1])
            for index in range(2):
                test=p.copy(); test[index]=start[index]
                if np.linalg.norm(self.screen(p)-self.screen(test))<6:
                    p=test; self.snap_marker=p
        return p.tolist()

    def apply(self, candidate, done=None, reject_redundant=False):
        if self.solving:
            return
        self.solving=True; self.problem=[]; self.draw()
        old_dof=self.session.result.dof
        def completed(result,error):
            if self.closed:
                return
            self.solving=False
            if error or not result.success:
                self.draw()
                self.show_error(error or result.message,() if error else result.problem)
                return
            if reject_redundant and result.dof == old_dof:
                self.draw(); self.show_error("The constraint is redundant. The sketch already defines this relationship.")
                return
            self.session.commit(candidate,result)
            self.selection[:]=[]
            if done:
                done()
            self.draw()
        self.worker.submit(candidate,completed)

    def pointer(self, stage, h, v, dragged):
        raw=[h,v]
        if self.solving:
            return
        if stage == "press":
            self.press=raw
            if self.tool == "Select":
                ref=self.hit(raw)
                shift=bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
                if ref is None:
                    self.selection.clear()
                elif shift:
                    if ref in self.selection:
                        self.selection.remove(ref)
                    else:
                        self.selection.append(ref)
                elif ref not in self.selection:
                    self.selection[:]=[ref]
                self.drag_ref=ref
                self.drag_before=deepcopy(self.sketch)
                self.drag_start=raw
                self.drag_label=None
                self.draw()
            return
        if self.tool == "Select":
            if stage == "hover":
                ref=self.hit(raw)
                if ref != self.preselection:
                    self.preselection=ref; self.draw()
                return
            if self.drag_ref and dragged:
                if self.drag_ref[0] == "c":
                    self.drag_label=raw
                    c=next(c for c in self.sketch["constraints"] if c["id"] == self.drag_ref[1])
                    c["label"]=raw; self.annotations.update()
                elif self.drag_ref != sk.ORIGIN:
                    target=self.snapped(raw)
                    reference=self.drag_ref
                    if sk.is_point(self.sketch,reference):
                        targets=(reference,target)
                    elif reference[0] == "e":
                        refs=sk.endpoints(self.drag_before,reference)
                        e=sk.entity(self.drag_before,reference)
                        if e["kind"] == "arc":
                            refs+=[("p",e["center"])]
                        offset=np.subtract(raw,self.drag_start)
                        targets=[(r,(sk.position(self.drag_before,r)+offset).tolist()) for r in refs]
                    else:
                        return
                    if stage == "move":
                        def preview(result,error):
                            if not self.closed and self.drag_ref == reference and not error and result.success:
                                self.drag_candidate=result.sketch; self.draw(result.sketch)
                        self.worker.submit(self.drag_before,preview,drag=targets)
                    else:
                        self.solving=True
                        before=self.drag_before; reference=self.drag_ref
                        def released(result,error):
                            self.solving=False
                            if self.closed:
                                return
                            if not error and result.success:
                                self.session.commit(before,result)
                            self.draw()
                            if error or not result.success:
                                self.show_error(error or "The point cannot move while preserving its constraints.",() if error else result.problem)
                        self.worker.submit(before,released,drag=targets)
            if stage == "release":
                if self.drag_label is not None:
                    after=deepcopy(self.sketch); self.session.sketch=self.drag_before
                    self.session.commit(after)
                self.drag_ref=None; self.drag_candidate=None
                self.draw()
            return
        if self.tool in CONSTRAINTS or self.tool in DIMENSIONS:
            if stage == "release":
                ref=self.hit(raw,include_labels=False)
                if ref and ref not in self.selection:
                    self.selection.append(ref)
                    self.draw(); self.try_constraint()
            return
        if self.tool == "trim":
            if stage in ("hover","move","release"):
                ref=self.hit(raw,include_labels=False); self.preview=None
                if ref and ref[0] == "e" and sk.curve(self.sketch,ref)["kind"] != "point":
                    try:
                        candidate,self.preview,removed=sk.trim(self.sketch,ref,raw)
                        self.draw()
                        self.window.statusBar().showMessage(f"Click to remove the red segment. {len(removed)} constraint(s) will be removed: "+", ".join(map(str,removed)))
                        if stage == "release":
                            self.preview=None; self.apply(candidate)
                    except ValueError as error:
                        self.show_error(str(error))
                else:
                    self.draw()
            return
        xy=self.snapped(raw)
        if stage in ("hover","move"):
            self.hover=xy; self.draw(); return
        if stage != "release":
            return
        if dragged and not self.pending and self.tool in ("rectangle","circle","line","axis"):
            self.pending=[self.snapped(self.press)]
        self.create_click(xy)

    def create_click(self, xy, numeric=False):
        candidate=deepcopy(self.sketch)
        try:
            if self.tool == "point":
                p=sk.point(candidate,xy); identifier=sk.allocate(candidate)
                candidate["entities"].append({"id":identifier,"kind":"point","point":p[1],"construction":True})
                if numeric:
                    self.coordinate_dimensions(candidate,p,xy)
                self.apply(candidate); return
            if not self.pending:
                self.numeric_anchor=numeric
                self.pending=[xy]; self.draw(); return
            start=self.pending[-1]
            if self.tool == "arc" and len(self.pending)==1:
                if np.linalg.norm(np.subtract(xy,start))<sk.EPS:
                    raise sk.SketchError("Select a start point away from the center.")
                self.numeric_arc_start=numeric
                self.pending.append(xy); self.draw(); return
            if self.tool in ("line","axis","profile"):
                closed=self.tool == "profile" and len(self.pending)>1 and np.linalg.norm(np.subtract(xy,self.pending[0]))<sk.DIST_TOL
                ref=sk.add_line(candidate,start,xy,self.construction or self.tool == "axis",self.auto)
                if self.tool == "axis":
                    sk.entity(candidate,ref)["axis"]=True
                if numeric:
                    self.coordinate_dimensions(candidate,sk.endpoints(candidate,ref)[1],xy)
                new_pending=([] if closed else self.pending+[xy]) if self.tool == "profile" else []
            elif self.tool == "rectangle":
                ref=sk.add_rectangle(candidate,self.pending[0],xy,numeric)[0]
                for e in candidate["entities"][-4:]:
                    e["construction"]=self.construction
                new_pending=[]
            elif self.tool == "circle":
                ref=sk.add_circle(candidate,self.pending[0],float(np.linalg.norm(np.subtract(xy,self.pending[0]))),self.construction)
                if self.auto:
                    center=("p",sk.entity(candidate,ref)["center"])
                    targets=sk.connection_targets(self.sketch)
                    target=next((r for r in targets if np.linalg.norm(sk.position(candidate,center)-sk.position(candidate,r))<sk.DIST_TOL),None)
                    if target:
                        sk.add_constraint(candidate,"coincident",[center,target])
                if numeric:
                    sk.add_constraint(candidate,"diameter",[ref],2*sk.entity(candidate,ref)["radius"])
                new_pending=[]
            elif self.tool == "arc":
                center,start=map(np.array,self.pending)
                d=start-center; end=np.subtract(xy,center)
                if numeric and abs(np.linalg.norm(end)-np.linalg.norm(d))>sk.DIST_TOL:
                    raise sk.SketchError("The numeric endpoint must lie on the arc circle. Use the same radius as the start point.")
                a=math.atan2(d[1],d[0]); b=(math.atan2(end[1],end[0])-a)%sk.TAU+a
                ref=sk.add_arc(candidate,center,float(np.linalg.norm(d)),a,b,self.construction)
                if self.auto:
                    for endpoint in [("p",sk.entity(candidate,ref)["center"]),("start",ref[1]),("end",ref[1])]:
                        match=next((r for r in sk.connection_targets(self.sketch) if np.linalg.norm(sk.position(candidate,endpoint)-sk.position(candidate,r))<sk.DIST_TOL),None)
                        if match is not None:
                            sk.add_constraint(candidate,"coincident",[endpoint,match])
                if self.numeric_arc_start:
                    self.coordinate_dimensions(candidate,("start",ref[1]),start)
                if numeric:
                    self.coordinate_dimensions(candidate,("end",ref[1]),sk.position(candidate,("end",ref[1])))
                new_pending=[]
            else:
                return
            if self.numeric_anchor:
                e=sk.entity(candidate,ref)
                anchor=("p",e["center"]) if e["kind"] in ("circle","arc") else sk.endpoints(candidate,ref)[0]
                # Origin coincidence already drives both coordinates.
                if np.linalg.norm(sk.position(candidate,anchor))>sk.DIST_TOL or not self.auto:
                    self.coordinate_dimensions(candidate,anchor,sk.position(candidate,anchor))
            self.numeric_anchor=False; self.numeric_arc_start=False
            self.pending=new_pending; self.hover=None
            self.apply(candidate)
        except ValueError as error:
            self.show_error(str(error))

    def coordinate_dimensions(self,candidate,ref,xy):
        for kind,value in zip(("dx","dy"),xy):
            sk.add_constraint(candidate,kind,[sk.ORIGIN,ref],float(value))

    def numeric(self):
        if self.solving:
            return
        self.close_input()
        xy=self.hover or [0.,0.]
        if self.tool == "Select":
            self.try_constraint(force_dimension=True); return
        if self.tool in CONSTRAINTS or self.tool in DIMENSIONS:
            self.try_constraint(); return
        if not self.pending or self.tool == "point":
            self.input=NumericInput(self,[("X (mm)",xy[0]),("Y (mm)",xy[1])],
                                    lambda v:self.create_click([v["X (mm)"],v["Y (mm)"]],numeric=True))
        elif self.tool == "rectangle":
            def rectangle(v):
                if min(v["Width (mm)"],v["Height (mm)"])<=sk.EPS:
                    raise sk.SketchError("Width and height must be positive.")
                a=self.pending[0]; self.create_click([a[0]+v["Width (mm)"],a[1]+v["Height (mm)"]],True)
            self.input=NumericInput(self,[("Width (mm)",20),("Height (mm)",10)],rectangle)
        elif self.tool == "circle":
            def circle(v):
                if v["Diameter (mm)"]<=2*sk.EPS:
                    raise sk.SketchError("Diameter must be positive.")
                a=self.pending[0]; self.create_click([a[0]+v["Diameter (mm)"]/2,a[1]],True)
            self.input=NumericInput(self,[("Diameter (mm)",10)],circle)
        else:
            self.input=NumericInput(self,[("X (mm)",xy[0]),("Y (mm)",xy[1])],
                                    lambda v:self.create_click([v["X (mm)"],v["Y (mm)"]],numeric=True))

    def try_constraint(self, force_dimension=False):
        refs=[r for r in self.selection if r[0] != "c"]
        kind="dimension" if force_dimension else self.tool
        if kind == "dimension":
            if not refs:
                return
            if len(refs)==1:
                if sk.is_point(self.sketch,refs[0]):
                    refs=[sk.ORIGIN,refs[0]]; kind="dx"
                else:
                    kind="length" if sk.curve(self.sketch,refs[0])["kind"] == "line" else "diameter"
            else:
                kind="angle" if all(not sk.is_point(self.sketch,r) and sk.curve(self.sketch,r)["kind"] == "line" for r in refs) else "distance"
        required=1 if kind in ("horizontal","vertical","fix","length","radius","diameter") else 3 if kind == "symmetry" else 2
        if len(refs)<required:
            return
        if len(refs)>required:
            self.show_error(f"Select exactly {required} element(s). Shift-click to remove extra selections."); return
        try:
            candidate=deepcopy(self.sketch)
            if kind == "fix":
                old=[c for c in candidate["constraints"] if c["kind"] == "fix" and c["refs"] == refs]
                if old:
                    candidate["constraints"]=[c for c in candidate["constraints"] if c not in old]
                    self.apply(candidate); return
            if kind in ("length","distance","dx","dy","angle","radius","diameter"):
                value=self.measure(kind,refs)
                # Validate the selection before opening the numeric editor.
                sk.add_constraint(candidate,kind,refs,value)
                self.input=NumericInput(self,[("Value (deg)" if kind == "angle" else "Value (mm)",value)],
                                        lambda v:self.add_dimension(kind,refs,next(iter(v.values()))),DIMENSIONS[kind])
            else:
                sk.add_constraint(candidate,kind,refs)
                self.apply(candidate,reject_redundant=True)
        except ValueError as error:
            self.show_error(str(error))

    def measure(self, kind, refs):
        if kind in ("length","radius","diameter"):
            e=sk.curve(self.sketch,refs[0])
            if kind == "length":
                return float(np.linalg.norm(np.subtract(*e["points"])))
            return e["radius"]*(2 if kind == "diameter" else 1)
        if kind in ("dx","dy"):
            return float((sk.position(self.sketch,refs[1])-sk.position(self.sketch,refs[0]))[int(kind == "dy")])
        if kind == "angle":
            a,b=[sk._unit(sk.curve(self.sketch,r)) for r in refs]
            return math.degrees(math.atan2(sk._cross(a,b),np.dot(a,b)))
        c={"kind":"distance","refs":refs,"value":0}
        return abs(float(sk.constraint_residual(self.sketch,c)[-1]))

    def add_dimension(self, kind, refs, value):
        candidate=deepcopy(self.sketch)
        sk.add_constraint(candidate,kind,refs,value)
        self.apply(candidate,reject_redundant=True)

    def edit_dimension(self, identifier):
        c=next(c for c in self.sketch["constraints"] if c["id"] == identifier)
        if "value" not in c:
            self.selection[:]=[("c",identifier)]; self.draw(); return
        self.close_input()
        def apply(v):
            candidate=deepcopy(self.sketch)
            changed=next(c for c in candidate["constraints"] if c["id"] == identifier)
            value=next(iter(v.values()))
            if changed["kind"] in ("length","radius","diameter") and value<=sk.EPS or changed["kind"] == "distance" and value<0:
                raise sk.SketchError("Enter a positive dimension.")
            changed["value"]=value
            self.apply(candidate)
        self.input=NumericInput(self,[("Value (deg)" if c["kind"] == "angle" else "Value (mm)",c["value"])],apply,"Edit Dimension")

    def constraint_anchor(self, c):
        values=[]
        for ref in c["refs"]:
            if sk.is_point(self.sketch,ref):
                values.append(sk.position(self.sketch,ref))
            else:
                e=sk.curve(self.sketch,ref)
                values.append(np.mean(e["points"],axis=0) if e["kind"] == "line" else np.array(e["center"])+[e["radius"],0])
        return np.mean(values,axis=0).tolist()

    def dimension_paths(self,c,label):
        refs=c["refs"]; kind=c["kind"]
        if kind in ("radius","diameter"):
            e=sk.curve(self.sketch,refs[0]); center=np.array(e["center"])
            direction=np.subtract(label,center); direction/=max(np.linalg.norm(direction),1e-12)
            a=center-direction*e["radius"] if kind == "diameter" else center
            b=center+direction*e["radius"]
        elif kind == "length":
            a,b=sk.curve(self.sketch,refs[0])["points"]
        elif len(refs)==2 and all(sk.is_point(self.sketch,r) for r in refs):
            a,b=[sk.position(self.sketch,r) for r in refs]
        else:
            return [(self.constraint_anchor(c),label)]
        a,b=np.array(a),np.array(b); label=np.array(label)
        if kind == "dx":
            aa,bb=[a[0],label[1]],[b[0],label[1]]
        elif kind == "dy":
            aa,bb=[label[0],a[1]],[label[0],b[1]]
        elif kind in ("radius","diameter"):
            return [(a,b)]
        else:
            d=b-a; n=np.array([-d[1],d[0]])/max(np.linalg.norm(d),1e-12)
            offset=np.dot(label-(a+b)/2,n)*n; aa,bb=a+offset,b+offset
        return [(a,aa),(b,bb),(aa,bb)]

    def delete(self):
        if self.solving:
            return
        candidate=deepcopy(self.sketch)
        ids={r[1] for r in self.selection if r[0] == "e"}
        point_ids={r[1] for r in self.selection if r[0] == "p"}
        ids.update(e["id"] for e in candidate["entities"] if any(e.get(k) in point_ids for k in ("p1","p2","center","point")))
        deleted_points={e[k] for e in candidate["entities"] if e["id"] in ids for k in ("p1","p2","center","point") if k in e}
        candidate["entities"]=[e for e in candidate["entities"] if e["id"] not in ids]
        candidate["constraints"]=[c for c in candidate["constraints"] if ("c",c["id"]) not in self.selection and not any(r[1] in (deleted_points if r[0] == "p" else ids) for r in c["refs"])]
        sk.prune_points(candidate)
        self.apply(candidate)

    def undo(self):
        if not self.solving:
            self.close_input(); self.pending=[]; self.session.undo(); self.problem=[]; self.draw()

    def redo(self):
        if not self.solving:
            self.close_input(); self.pending=[]; self.session.redo(); self.problem=[]; self.draw()

    def escape(self):
        if self.input:
            self.close_input(); return
        self.pending=[]; self.drag_ref=None; self.preview=None
        self.tool="Select"; self.selection.clear(); self.draw()

    def toggle_construction(self):
        if self.solving:
            return
        self.construction=not self.construction
        candidate=deepcopy(self.sketch)
        for e in candidate["entities"]:
            if ("e",e["id"]) in self.selection:
                e["construction"]=self.construction
        if candidate != self.sketch:
            self.apply(candidate)
        else:
            self.draw()
