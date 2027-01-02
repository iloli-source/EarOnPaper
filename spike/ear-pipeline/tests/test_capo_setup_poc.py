import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from pathlib import Path
import pytest
from lxml import etree
from earpipe.contracts import QuantizedNote
from earpipe.services.notate.tab_playability import GuitarSetup, DEFAULT_SETUP, UnplayableTabError, solve_playable, _verify_result
from earpipe.services.notate.tab_musicxml import write_tab_musicxml, _readback, DIVISIONS
from earpipe.services.notate.musicxml_read import notes_from_musicxml
from earpipe.services.notate.dispatch import DispatchContext, dispatch_format

def q(m,s=0,d=1):return QuantizedNote(s,d,m,.9)
def signature(ns):return Counter((n.midi,round(n.start_beats,6),round(n.dur_beats,6)) for n in ns)

def test_capo_shifted_open_string_preserves_actual_pitch():
 setup=GuitarSetup(capo=2)
 notes=[q(42),q(66)]
 r=solve_playable(notes,setup=setup)
 assert [a.fret for a in r]==[0,0]
 assert DEFAULT_SETUP.sounding_tuning[0]==40
 _verify_result(notes,r,setup=setup)

def test_drop_d():
 setup=GuitarSetup(tuning=(38,45,50,55,59,64))
 r=solve_playable([q(38)],setup=setup)
 assert r[0].string==0 and r[0].fret==0
 with pytest.raises(UnplayableTabError):solve_playable([q(38)])

@pytest.mark.parametrize('kwargs',[{'tuning':(40,45)},{'capo':-1},{'capo':20},{'capo':2.0},{'max_fret':25},{'tuning':(40,45,50,55,59,120)}])
def test_invalid_setup(kwargs):
 with pytest.raises(ValueError):GuitarSetup(**kwargs)

def test_capo_relative_limit():
 setup=GuitarSetup(capo=2,max_fret=19)
 r=solve_playable([q(83)],setup=setup)
 assert r[0].fret==17 and r[0].string==5
 with pytest.raises(UnplayableTabError):solve_playable([q(84)],setup=setup)

def test_config_no_cross_thread_mutation():
 def call(i):
  setup=GuitarSetup(capo=i%3)
  r=solve_playable([q(40+setup.capo)],setup=setup)
  return r[0].fret
 with ThreadPoolExecutor(max_workers=4) as ex:assert list(ex.map(call,range(18)))==[0]*18

@pytest.mark.parametrize('setup,notes',[(GuitarSetup(capo=2),[q(42,0,2),q(66),q(67,1,2)]),(GuitarSetup(tuning=(38,45,50,55,59,64)),[q(38,3,2),q(64,4,1)]),(GuitarSetup(),[q(40,0,2),q(64),q(65,1)])])
def test_xml_schema_and_independent_reader(tmp_path,setup,notes):
 dest=write_tab_musicxml(notes,tmp_path/'test.musicxml',setup=setup)
 root=ET.parse(dest)
 assert int(root.findtext('.//staff-details/capo','0'))==setup.capo
 back,bpm=notes_from_musicxml(dest)
 assert signature(back)==signature(notes);assert bpm==120
 schema_dir=Path(__file__).parent/'schemas/musicxml40'
 class Resolver(etree.Resolver):
  def resolve(self,url,id,context):
   f=schema_dir/url.rsplit('/',1)[-1]
   if f.is_file():return self.resolve_filename(str(f),context)
 parser=etree.XMLParser(no_network=True,resolve_entities=False);parser.resolvers.add(Resolver())
 etree.XMLSchema(etree.parse(str(schema_dir/'musicxml.xsd'),parser)).assertValid(etree.parse(str(dest),parser))

def test_writer_fails_before_replacing(tmp_path):
 f=tmp_path/'out.musicxml';f.write_text('old')
 with pytest.raises(UnplayableTabError):write_tab_musicxml([q(40)],f,setup=GuitarSetup(capo=2))
 assert f.read_text()=='old'

def test_dispatch_config(tmp_path):
 notes=[q(42),q(66)]
 f=tmp_path/'dispatch.musicxml'
 dispatch_format('tabxml',DispatchContext(notes,120,'test',beats_per_measure=4,guitar_setup=GuitarSetup(capo=2)),f)
 assert ET.parse(f).findtext('.//staff-details/capo')=='2'
 assert signature(notes_from_musicxml(f)[0])==signature(notes)

def test_held_same_string_fails():
 with pytest.raises(UnplayableTabError):
  solve_playable([q(42,0,2),q(42,1,1)],setup=GuitarSetup(capo=2))
