"""LAN-only authenticated Mini dashboard. No shell execution or arbitrary file API."""
import argparse,getpass,hashlib,hmac,http.cookies,ipaddress,json,mimetypes,secrets,signal,threading,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from panel_data import ROOT,atomic_json,read_json

STATIC=ROOT/'panel'

def password_record(password):
    salt=secrets.token_hex(16)
    return {'salt':salt,'iterations':400000,'hash':hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),400000).hex()}

class PanelServer(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,address,root=ROOT,auth_file=None):
        self.root=Path(root)
        self.auth_file=Path(auth_file) if auth_file else self.root.parent/'runtime/panel_auth.json'
        self.sessions={};self.failures={};self.session_lock=threading.Lock()
        super().__init__(address,Handler)
    def server_close(self):
        from codex_auth import _managers,_managers_lock
        from ai_backend_settings import shared_root
        with _managers_lock:item=_managers.get(str(shared_root(self.root).resolve()))
        if item:item.close()
        super().server_close()
    def login(self,password,ip):
        now=time.monotonic()
        with self.session_lock:
            self.failures={k:[t for t in v if now-t<60] for k,v in self.failures.items() if v and now-v[-1]<60}
            if len(self.failures.get(ip,[]))>=5:raise ValueError('Zu viele Versuche. Bitte warte eine Minute.')
        record=read_json(self.auth_file,{})
        try:
            digest=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(record['salt']),int(record['iterations'])).hex()
            valid=hmac.compare_digest(digest,record['hash'])
        except (KeyError,ValueError,TypeError):valid=False
        with self.session_lock:
            if not valid:
                self.failures.setdefault(ip,[]).append(now)
                return None
            self.failures.pop(ip,None)
            self.sessions={k:v for k,v in self.sessions.items() if v>now}
            token=secrets.token_urlsafe(32);self.sessions[token]=now+28800
            return token

class Handler(BaseHTTPRequestHandler):
    server_version='SpoofooglePanel/0.6'
    def log_message(self,*args):pass
    def ingress_request(self):
        # Trust ingress headers only when the TCP peer is the Supervisor proxy.
        # This prevents LAN clients from spoofing the header to bypass HA login.
        try:
            peer=ipaddress.ip_address(self.client_address[0])
        except ValueError:
            return False
        if str(peer)!='172.30.32.2':
            return False
        value=self.headers.get('X-Forwarded-Prefix') or self.headers.get('X-Ingress-Path','')
        return value.startswith('/api/hassio_ingress/') and len(value)<256

    def allowed(self):
        if self.ingress_request():return True
        try:
            return ipaddress.ip_address(self.client_address[0]).is_loopback and urlsplit(self.path).path=='/api/health'
        except ValueError:
            return False
    def cookie(self):
        try:
            cookies=http.cookies.SimpleCookie();cookies.load(self.headers.get('Cookie',''))
            return cookies['mini_session'].value if 'mini_session' in cookies else ''
        except http.cookies.CookieError:return ''
    def authenticated(self):
        if self.ingress_request():return True
        with self.server.session_lock:return self.server.sessions.get(self.cookie(),0)>time.monotonic()
    def reply(self,status,data,content_type='application/json; charset=utf-8',cookie=None):
        payload=json.dumps(data,ensure_ascii=False).encode() if isinstance(data,(dict,list)) else data
        self.send_response(status);self.send_header('Content-Type',content_type)
        self.send_header('Content-Length',str(len(payload)));self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; media-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'self'")
        if cookie:self.send_header('Set-Cookie',cookie)
        self.end_headers()
        try:self.wfile.write(payload)
        except (BrokenPipeError,ConnectionResetError):pass
    def do_GET(self):
        if not self.allowed():return self.reply(403,{'error':'Dostęp tylko z sieci lokalnej.'})
        path=urlsplit(self.path).path
        if path=='/api/session':return self.reply(200,{'configured':self.server.auth_file.is_file(),'authenticated':self.authenticated()})
        if path=='/api/health':
            if not ipaddress.ip_address(self.client_address[0]).is_loopback:return self.reply(404,{'error':'Not found'})
            from release_updates import version
            return self.reply(200,{'version':version(self.server.root.parent),'ready':True})
        if path.startswith('/api/'):
            if not self.authenticated():return self.reply(401,{'error':'Bitte anmelden.'})
            if path=='/api/google-assistant-bridge':
                try:
                    from google_assistant_bridge import generate
                    project_id=parse_qs(urlsplit(self.path).query).get('project_id',[''])[0]
                    return self.reply(200,generate(project_id))
                except ValueError as error:return self.reply(400,{'error':str(error)})
                except Exception:return self.reply(503,{'error':'Die Google-Assistant-Konfiguration konnte nicht erstellt werden. Prüfe Home Assistant und die Voice-Hub-Freigaben.'})
            if path=='/api/voice-hub':
                try:
                    from ha_native import status as ha_status
                    from voice_commands import load as load_commands
                    from voice_audit import recent as recent_history
                    from voice_watchdog import snapshot as watchdog_snapshot
                    ha=ha_status()
                    if not isinstance(ha,dict):ha={'connected':False,'message':'Home Assistant lieferte einen ungültigen Status.'}
                    ha.setdefault('entities',[])
                    ha.setdefault('devices',[])
                    ha.setdefault('allowed_count',0)
                    ha.setdefault('device_count',0)
                    commands_error=None
                    try:
                        commands=load_commands(self.server.root)
                    except Exception as error:
                        commands=[]
                        commands_error=type(error).__name__
                    speakers_data={}
                    speaker_error=None
                    try:
                        from speaker_panel import snapshot as speaker_snapshot
                        speakers_data=speaker_snapshot(self.server.root,'all')
                    except Exception as error:
                        speaker_error=type(error).__name__
                    speakers=[]
                    for item in speakers_data.get('speakers',[]) if isinstance(speakers_data,dict) else []:
                        if not isinstance(item,dict):continue
                        speakers.append({key:item.get(key) for key in (
                            'speaker_id','name','room','ip','model','driver','status','status_label',
                            'profile_ready','agent_available','standalone','actions','health','report',
                            'resume_on_startup','setup','status_severity'
                        )})
                    return self.reply(200,{
                        'ha':ha,
                        'commands':commands,
                        'commands_error':commands_error,
                        'history':recent_history(120),
                        'watchdog':watchdog_snapshot(),
                        'speakers':speakers,
                        'speaker_error':speaker_error,
                        'device_manager_ready':speakers_data.get('device_manager_ready',False) if isinstance(speakers_data,dict) else False,
                        'speaker_scan_at':speakers_data.get('last_scan') if isinstance(speakers_data,dict) else None,
                        'voice_stats':speakers_data.get('stats',{}) if isinstance(speakers_data,dict) else {},
                    })
                except Exception as error:
                    return self.reply(200,{
                        'ha':{'connected':False,'message':'Status konnte nicht vollständig geladen werden.','entities':[],'devices':[],'allowed_count':0,'device_count':0},
                        'commands':[],'commands_error':type(error).__name__,
                        'history':[],'watchdog':{'healthy':False,'message':'Watchdog-Status nicht verfügbar.'},
                        'speakers':[],'speaker_error':type(error).__name__,
                        'device_manager_ready':False,'speaker_scan_at':None,'voice_stats':{},
                    })
            if path=='/api/diagnostics/logs':
                try:
                    import os
                    from pathlib import Path
                    project=self.server.root.parent
                    data_dir=Path(os.environ.get('SPOOFOOGLE_DATA_DIR','/data/spoofoogle'))
                    log_dir=project/'logs'
                    candidates=[
                        ('Sprachverlauf',data_dir/'voice_history.jsonl'),
                        ('Native Sprachtransport',log_dir/'native_turns.jsonl'),
                        ('Spracherkennung-Diagnose',log_dir/'stt_diagnostic_turns.jsonl'),
                    ]
                    candidates.extend(('Lautsprechertransport '+p.stem.removeprefix('device_transport_'),
                                       p) for p in sorted(log_dir.glob('device_transport_*.log')))
                    files=[]
                    for label,file in candidates:
                        exists=file.is_file()
                        item={'name':label,'exists':exists,'available':False,'bytes':0,'updated_at':None,'entries':0}
                        if exists:
                            stat=file.stat()
                            item.update(available=stat.st_size>0,bytes=stat.st_size,updated_at=stat.st_mtime)
                            # Bounded tail read: diagnostics never loads an unbounded log into memory.
                            with file.open('rb') as source:
                                source.seek(max(0,stat.st_size-65536))
                                tail=source.read()
                            item['entries']=sum(1 for line in tail.splitlines() if line.strip())
                        files.append(item)
                    manager=project/'runtime/device_manager.json'
                    manager_state={}
                    if manager.is_file():
                        try: manager_state=json.loads(manager.read_text(encoding='utf-8'))
                        except (OSError,ValueError): manager_state={}
                    updated=manager_state.get('updated')
                    manager_ok=manager_state.get('running') is True and isinstance(updated,(int,float)) and time.time()-updated<10
                    try:
                        from setup_tls import audit as audit_tls
                        tls_state=audit_tls(self.server.root)
                    except Exception as error:
                        tls_state={'ready':False,'code':type(error).__name__}
                    return self.reply(200,{
                        'checked_at':time.time(),
                        'log_directory_available':log_dir.is_dir(),
                        'files':files,
                        'tls':{'ready':bool(tls_state.get('ready')),'code':tls_state.get('code'),
                               'known_revoked_intermediate':bool(tls_state.get('known_revoked_intermediate'))},
                        'device_manager':{'running':manager_ok,'last_heartbeat':updated,
                                          'active_workers':len(manager_state.get('active_keys',[])) if isinstance(manager_state.get('active_keys',[]),list) else 0},
                    })
                except Exception as error:
                    return self.reply(503,{'error':'Protokollprüfung fehlgeschlagen: '+type(error).__name__})
            if path=='/api/voice-history':
                try:
                    from voice_audit import recent as recent_history
                    limit=int(parse_qs(urlsplit(self.path).query).get('limit',['100'])[0])
                    return self.reply(200,{'history':recent_history(limit)})
                except (ValueError,TypeError):
                    return self.reply(400,{'error':'Ungültige Verlaufsbegrenzung.'})
                except Exception:
                    return self.reply(503,{'error':'Sprachverlauf konnte nicht geladen werden.'})
            if path=='/api/voice-commands':
                try:
                    from voice_commands import load
                    from ha_native import snapshot
                    from voice_watchdog import snapshot as watchdog_snapshot
                    return self.reply(200,{'commands':load(self.server.root),'entities':snapshot()['entities'],'watchdog':watchdog_snapshot()})
                except Exception:return self.reply(503,{'error':'Direktbefehle oder Home-Assistant-Geräte konnten nicht geladen werden.'})
            if path=='/api/ha-native':
                try:
                    from ha_native import snapshot
                    return self.reply(200,snapshot())
                except Exception:
                    return self.reply(503,{'connected':False,'message':'Home Assistant ist nicht erreichbar. Prüfe Supervisor-API und Add-on-Berechtigungen.'})
            if path=='/api/state':
                try:
                    from speaker_panel import snapshot as speaker_snapshot
                    from ha_native import verify_voice_assistant_policy
                    selection=parse_qs(urlsplit(self.path).query).get('speaker',['all'])[0]
                    result=speaker_snapshot(self.server.root,selection)
                    try:
                        policy=verify_voice_assistant_policy()
                        result.setdefault('limits',{})['ha_policy_enforced']=bool(policy.get('synchronized'))
                        result['limits']['ha_policy_status']='synchronized' if policy.get('synchronized') else 'mismatch'
                    except Exception as error:
                        result.setdefault('limits',{})['ha_policy_enforced']=False
                        result['limits']['ha_policy_status']='unavailable'
                        result['limits']['ha_policy_error']=type(error).__name__
                    return self.reply(200,result)
                except ValueError as error:return self.reply(400,{'error':str(error)})
                except Exception:return self.reply(500,{'error':'Die Daten der Oberfläche konnten nicht gelesen werden.'})
            if path=='/api/codex/auth':
                from codex_auth import manager
                return self.reply(200,{'codex_auth':manager(self.server.root).status()})
            if path=='/api/codex/models':
                try:
                    from codex_model_catalog import available_models
                    return self.reply(200,available_models())
                except ValueError as error:return self.reply(400,{'error':str(error)})
            if path=='/api/ai/models':
                try:
                    from api_model_catalog import available_models
                    return self.reply(200,available_models(self.server.root))
                except ValueError as error:return self.reply(400,{'error':str(error)})
            if path=='/api/ai':
                from ai_backend_settings import public_state
                return self.reply(200,{'ai_backend':public_state(self.server.root)})
            if path=='/api/environment':
                from deployment_settings import state
                return self.reply(200,state(self.server.root))
            if path=='/api/environment/detect':
                try:
                    from network_environment import detect
                    return self.reply(200,{'configuration':detect()})
                except Exception:return self.reply(400,{'error':'Das Netzwerk konnte nicht eindeutig erkannt werden. Bitte ergänze die Angaben manuell.'})
            if path=='/api/speakers/room':
                try:
                    from speaker_rooms import read
                    selection=parse_qs(urlsplit(self.path).query).get('speaker_id',[''])[0]
                    return self.reply(200,read(selection,self.server.root))
                except ValueError as error:return self.reply(400,{'error':str(error)})
                except Exception:return self.reply(502,{'error':'Der Raum konnte nicht aus Home Assistant gelesen werden. Bitte versuche es erneut.'})
            if path=='/api/speakers/setup/diagnostics':
                try:
                    from speaker_registry import canonical_id
                    from speaker_setup_diagnostics import report
                    selection=parse_qs(urlsplit(self.path).query).get('speaker_id',[''])[0]
                    return self.reply(200,report(self.server.root,canonical_id(selection,self.server.root)))
                except ValueError:return self.reply(400,{'error':'Der Bericht für diesen Lautsprecher konnte nicht erstellt werden. Bitte aktualisiere die Liste.'})
                except Exception:return self.reply(500,{'error':'Der Diagnosebericht konnte nicht erstellt werden.'})
            if path=='/api/areas':
                try:
                    from panel_areas import areas
                    return self.reply(200,{'areas':areas()})
                except Exception:return self.reply(502,{'error':'Home-Assistant-Räume konnten nicht gelesen werden. Prüfe die Supervisor-API.'})
            return self.reply(404,{'error':'Nieznany endpoint.'})
        if path=='/' and self.ingress_request():
            return self.reply(200,(STATIC/'voice-hub.html').read_bytes(),'text/html; charset=utf-8')
        if path=='/voice-hub':
            if not self.authenticated():return self.reply(401,{'error':'Bitte Home Assistant öffnen und anmelden.'})
            return self.reply(200,(STATIC/'voice-hub.html').read_bytes(),'text/html; charset=utf-8')
        if path=='/voice-hub.js':
            if not self.authenticated():return self.reply(401,{'error':'Bitte Home Assistant öffnen und anmelden.'})
            return self.reply(200,(STATIC/'voice-hub.js').read_bytes(),'application/javascript; charset=utf-8')
        if path=='/voice-commands':
            if not self.authenticated():return self.reply(401,{'error':'Zuerst im Spoofoogle-Dashboard anmelden.'})
            return self.reply(200,(STATIC/'voice-commands.html').read_bytes(),'text/html; charset=utf-8')
        if path=='/voice-commands.js':
            if not self.authenticated():return self.reply(401,{'error':'Zuerst im Spoofoogle-Dashboard anmelden.'})
            return self.reply(200,(STATIC/'voice-commands.js').read_bytes(),'application/javascript; charset=utf-8')
        if path=='/ha-native':
            if not self.authenticated():return self.reply(401,{'error':'Zuerst im Spoofoogle-Dashboard anmelden.'})
            return self.reply(200,(STATIC/'ha-native.html').read_bytes(),'text/html; charset=utf-8')
        if path=='/ha-native.js':
            if not self.authenticated():return self.reply(401,{'error':'Zuerst im Spoofoogle-Dashboard anmelden.'})
            return self.reply(200,(STATIC/'ha-native.js').read_bytes(),'application/javascript; charset=utf-8')
        files={'/':'index.html','/app.js':'app.js','/onboarding.js':'onboarding.js','/i18n.js':'i18n.js','/i18n_catalog.js':'i18n_catalog.js','/styles.css':'styles.css','/favicon.svg':'favicon.svg','/logo-mark.png':'logo-mark.png'}
        if path not in files:return self.reply(404,{'error':'Nie znaleziono.'})
        file=STATIC/files[path]
        try:return self.reply(200,file.read_bytes(),mimetypes.guess_type(file.name)[0] or 'application/octet-stream')
        except OSError:return self.reply(404,{'error':'Die Dateien der Oberfläche fehlen.'})
    def do_POST(self):
        if not self.allowed():return self.reply(403,{'error':'Dostęp tylko z sieci lokalnej.'})
        origin=self.headers.get('Origin')
        if self.headers.get('X-Mini-Panel')!='1' or (not self.ingress_request() and origin and origin!='http://'+self.headers.get('Host')):
            return self.reply(403,{'error':'Ungültige Herkunft der Anfrage.'})
        path=urlsplit(self.path).path
        if path=='/api/setup/tls' and not self.authenticated():return self.reply(401,{'error':'Bitte anmelden.'})
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=(96000 if path=='/api/setup/tls' else 262144 if path=='/api/settings' else 65536 if path=='/api/voice-commands' else 8192):return self.reply(413,{'error':'Die Anfrage ist zu groß.'})
            data=json.loads(self.rfile.read(size))
            if not isinstance(data,dict):raise ValueError('Ungültige Daten.')
        except (ValueError,UnicodeError):return self.reply(400,{'error':'Ungültige JSON-Daten.'})
        path=urlsplit(self.path).path
        if path=='/api/login':
            password=data.get('password')
            if not isinstance(password,str) or len(password)>1024:return self.reply(400,{'error':'Ungültiges Kennwort.'})
            try:token=self.server.login(password,self.client_address[0])
            except ValueError as error:return self.reply(429,{'error':str(error)})
            if token is None:return self.reply(401,{'error':'Ungültiges Kennwort.'})
            return self.reply(200,{'ok':True},cookie=f'mini_session={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=28800')
        if not self.authenticated():return self.reply(401,{'error':'Bitte anmelden.'})
        if path not in ('/api/login','/api/logout'):
            from release_updates import public_state as update_state
            if update_state(self.server.root.parent)['busy']:
                return self.reply(409,{'error':'Eine Aktualisierung läuft bereits.','code':'update_busy'})
        if path=='/api/voice-commands':
            try:
                if set(data)!={'commands'}:raise ValueError('Ungültige Direktbefehl-Daten.')
                from voice_commands import save
                return self.reply(200,save(self.server.root,data['commands']))
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(503,{'error':'Direktbefehle konnten nicht gespeichert werden.'})
        if path=='/api/ha-native/permissions':
            try:
                from ha_native import save_permissions
                return self.reply(200,save_permissions(data))
            except PermissionError as error:return self.reply(403,{'error':str(error)})
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(503,{'error':'Freigaben konnten nicht gespeichert werden. Home Assistant prüfen.'})
        if path=='/api/ha-native/service':
            try:
                from ha_native import call_service
                return self.reply(200,call_service(data))
            except PermissionError as error:return self.reply(403,{'error':str(error)})
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(502,{'error':'Home-Assistant-Dienst konnte nicht sicher ausgeführt werden.'})
        if path in ('/api/updates/check','/api/updates/install'):
            from release_updates import check,request_update,UpdateError
            try:
                if path.endswith('/check'):
                    if type(data.get('prereleases',False)) is not bool:raise UpdateError('invalid_request')
                    result=check(self.server.root.parent,data.get('prereleases',False))
                else:
                    if not isinstance(data.get('version'),str):raise UpdateError('check_required')
                    result=request_update(self.server.root.parent,data['version'])
                return self.reply(200,{'updates':result})
            except UpdateError as error:return self.reply(409,{'error':error.code,'code':error.code})
            except Exception:return self.reply(500,{'error':'update_failed','code':'update_failed'})
        if path=='/api/logout':
            with self.server.session_lock:self.server.sessions.pop(self.cookie(),None)
            return self.reply(200,{'ok':True},cookie='mini_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0')
        if path=='/api/speakers/setup':
            try:
                from speaker_setup import api
                return self.reply(200,api(data,self.server.root))
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(500,{'error':'Vorbereitung konnte nicht gestartet werden.'})
        if path=='/api/setup/tls/prepare':
            return self.reply(409,{'error':'Die automatische TLS-Erstellung ist dauerhaft gesperrt: Der Upstream-Mechanismus verwendet einen kompromittierten privaten CA-Schlüssel.','code':'unsafe_legacy_tls_bootstrap'})
        if path=='/api/setup/tls':
            try:
                from setup_tls import import_bundle,TLSSetupError
                return self.reply(200,{'tls':import_bundle(data,self.server.root)})
            except TLSSetupError as error:return self.reply(400,{'error':{'stop_speakers_before_tls_change':'Schalte die Lautsprecherverwaltung aus, bevor du das gemeinsame Zertifikatsbundle änderst.'}.get(error.code,'Das Zertifikatsbundle ist ungültig oder unvollständig.'),'code':error.code})
            except Exception:return self.reply(400,{'error':'Zertifikatsbundle konnte nicht geprüft werden.'})
        if path=='/api/environment':
            try:
                from deployment_settings import save
                return self.reply(200,{'environment':save(data,self.server.root)})
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(500,{'error':'Das Speichern der Umgebung konnte nicht bestätigt werden.'})
        if path=='/api/codex/auth':
            try:
                from codex_auth import manager
                action=data.get('action')
                if action not in ('start','cancel','status') or set(data)!=({'action','job_id'} if action=='cancel' else {'action'}):raise ValueError('Ungültiger Anmeldevorgang für Codex.')
                item=manager(self.server.root)
                value=item.start() if action=='start' else item.cancel(data['job_id']) if action=='cancel' else item.status(force=True)
                return self.reply(200,{'codex_auth':value})
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(500,{'error':'Der Anmeldevorgang für Codex konnte nicht ausgeführt werden.'})
        if path=='/api/ai/key/delete':
            try:
                from ai_backend_settings import delete_key
                return self.reply(200,{'ai_backend':delete_key(self.server.root,data)})
            except ValueError as error:return self.reply(400,{'error':str(error)})
        if path=='/api/ai/usage':
            try:
                if set(data)!={'provider'}:raise ValueError('Ungültige Anfrage zum KI-Verbrauch.')
                from ai_account_usage import snapshot
                return self.reply(200,snapshot(self.server.root,data['provider']))
            except ValueError as error:return self.reply(400,{'error':str(error)})
        if path=='/api/ai/models':
            try:
                if set(data)-{'api_key','provider'}:raise ValueError('Ungültige Anfrage für die Modellliste.')
                from api_model_catalog import available_models
                return self.reply(200,available_models(self.server.root,key=data.get('api_key'),provider=data.get('provider')))
            except ValueError as error:return self.reply(400,{'error':str(error)})
        if path in ('/api/ai','/api/ai/check'):
            try:
                from ai_backend_settings import save,check
                if path=='/api/ai/check' and data:raise ValueError('Der Verbindungstest benötigt keine zusätzlichen Angaben.')
                return self.reply(200,{'ai_backend':check(self.server.root) if path.endswith('/check') else save(self.server.root,data)})
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(500,{'error':'Die KI-Einstellungen konnten nicht bestätigt werden. Geheime Schlüssel werden nicht in Protokollen angezeigt.'})
        if path=='/api/speakers/remove':
            try:
                from speaker_retirement import remove
                return self.reply(200,remove(self.server.root,data))
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(500,{'error':'Das Löschen des Profils wurde nicht bestätigt. Bitte aktualisiere die Liste, bevor du es erneut versuchst.'})
        if path in ('/api/onboarding','/api/local-rooms'):
            try:
                if path=='/api/onboarding':
                    from installation_wizard import command
                    return self.reply(200,{'onboarding':command(self.server.root,data)})
                from local_rooms import save
                return self.reply(200,{'local_rooms':save(self.server.root,data)})
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(502,{'error':'Der Vorgang des Einrichtungsassistenten wurde nicht bestätigt. Bitte aktualisiere den Status, bevor du es erneut versuchst.'})
        if path in ('/api/mcp','/api/mcp/check'):
            try:
                from mcp_settings import save,check
                if path.endswith('/check'):
                    if data:raise ValueError('Der MCP-Test benötigt keine zusätzlichen Angaben.')
                    return self.reply(200,{'mcp':check(self.server.root)})
                return self.reply(200,{'ai_backend':save(self.server.root,data)})
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(500,{'error':'Die MCP-Einstellungen konnten nicht gespeichert werden. Die bisherige Konfiguration bleibt erhalten.'})
        if path=='/api/timers':
            try:
                from speaker_panel import timer_action
                return self.reply(200,timer_action(data,self.server.root))
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(500,{'error':'Der Timer konnte nicht geändert werden.'})
        if path=='/api/settings':
            try:
                from speaker_settings import save
                selection=data.pop('speaker_id','primary')
                if selection!='all':
                    from speaker_registry import resolve
                    resolve(selection,self.server.root)
                return self.reply(200,{'settings':save(self.server.root,selection,data)})
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(500,{'error':'Die Einstellungen konnten nicht gespeichert werden.'})
        if path=='/api/whisper/download':
            try:
                if set(data)!={'model'}:raise ValueError('Ungültige Download-Anfrage.')
                from voice_catalog import start_whisper_download
                return self.reply(200,start_whisper_download(data['model'],self.server.root))
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(500,{'error':'Der Download konnte nicht gestartet werden.'})
        if path=='/api/voices/download':
            try:
                if set(data)!={'voice_id'}:raise ValueError('Ungültige Download-Anfrage.')
                from voice_catalog import start_download
                return self.reply(200,start_download(data['voice_id'],self.server.root))
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(500,{'error':'Der Download konnte nicht gestartet werden.'})
        if path=='/api/voices/preview':
            try:
                if set(data)-{'voice_id','speed'}:raise ValueError('Ungültige Anfrage für eine Sprachprobe.')
                from voice_catalog import preview
                return self.reply(200,preview(data.get('voice_id'),data.get('speed',1.0),self.server.root),'audio/wav')
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(500,{'error':'Die Sprachprobe konnte nicht erstellt werden.'})
        if path=='/api/areas/name':
            try:
                if set(data)!={'id','name','expected_name'}:raise ValueError('Ungültige Anfrage für den Raumnamen.')
                from panel_areas import save_name
                return self.reply(200,save_name(data['id'],data['name'],data['expected_name'],self.server.root))
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(502,{'error':'Der Raumname wurde von Home Assistant nicht bestätigt. Bitte aktualisiere die Liste, bevor du es erneut versuchst.'})

        if path=='/api/areas':
            try:
                if set(data)!={'id','aliases','expected_aliases'}:raise ValueError('Ungültige Anfrage für die Aliasnamen.')
                from panel_areas import save_aliases
                return self.reply(200,save_aliases(data['id'],data['aliases'],self.server.root,expected=data['expected_aliases']))
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(502,{'error':'Das Speichern in Home Assistant konnte nicht bestätigt werden. Bitte aktualisiere die Aliasnamen, bevor du es erneut versuchst.'})
        if path=='/api/speakers/room':
            try:
                if set(data)!={'speaker_id','area_id','expected'}:raise ValueError('Ungültige Raumanfrage.')
                from speaker_rooms import save
                return self.reply(200,save(data['speaker_id'],data['area_id'],data['expected'],self.server.root))
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(502,{'error':'Das Speichern des Raums in Home Assistant wurde nicht bestätigt. Bitte öffne die Raumauswahl erneut, bevor du es wiederholst.'})
        if path=='/api/arbitration':
            try:
                if set(data)!={'mode','expected_mode'}:raise ValueError('Ungültige Anfrage zur Lautsprecherauswahl.')
                from arbitration_gate import save_mode
                return self.reply(200,save_mode(self.server.root,data['mode'],data['expected_mode']))
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(502,{'error':'Nie potwierdzono zmiany trybu.'})

        if path=='/api/speakers/room':
            try:
                if set(data)!={'speaker_id','area_id','expected'}:raise ValueError('Ungültige Raumzuordnungs-Anfrage.')
                from speaker_rooms import save
                return self.reply(200,save(data['speaker_id'],data['area_id'],data['expected'],self.server.root))
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(502,{'error':'Die Raumzuordnung konnte in Home Assistant nicht bestätigt werden.'})
        if path=='/api/speakers/control':
            try:
                if set(data)!={'speaker_id','action'}:raise ValueError('Ungültige Lautsprecheranfrage.')
                from speaker_registry import control
                return self.reply(200,control(data['speaker_id'],data['action'],self.server.root))
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(502,{'error':'Die Lautsprecheraktion konnte nicht ausgeführt werden.'})
        if path=='/api/devices/onboarding':
            try:
                if set(data)!={'action','id'}:raise ValueError('Ungültige Geräteanfrage.')
                from device_onboarding import preflight,request
                if data['action']=='check':return self.reply(200,preflight(data['id'],self.server.root))
                return self.reply(200,request(data['action'],data['id'],self.server.root))
            except ValueError as error:return self.reply(400,{'error':str(error)})
            except Exception:return self.reply(502,{'error':'Die Verbindung zum Lautsprecher konnte nicht bestätigt werden.'})
        if path=='/api/discover':
            try:
                from panel_discovery import scan
                count=scan(self.server.root)
                return self.reply(200,{'found':count})
            except ValueError as error:return self.reply(409,{'error':str(error)})
            except Exception:return self.reply(500,{'error':'Die Suche ist fehlgeschlagen. Bitte prüfe, ob mDNS im lokalen Netzwerk verfügbar ist.'})
        return self.reply(404,{'error':'Nieznany endpoint.'})

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host',default='0.0.0.0');parser.add_argument('--port',type=int,default=8088)
    parser.add_argument('--set-password',action='store_true')
    args=parser.parse_args();auth=ROOT.parent/'runtime/panel_auth.json'
    if args.set_password:
        password=getpass.getpass('Neues Kennwort für die Oberfläche (mindestens 8 Zeichen): ')
        confirm=getpass.getpass('Kennwort wiederholen: ')
        if password!=confirm or len(password)<8:raise SystemExit('Die Kennwörter müssen übereinstimmen und mindestens 8 Zeichen lang sein.')
        auth.parent.mkdir(parents=True,exist_ok=True);atomic_json(auth,password_record(password));auth.chmod(0o600)
        print('Kennwort für die Oberfläche gespeichert.');return
    if not auth.is_file():raise SystemExit('Lege zuerst ein Kennwort fest: python app/panel_server.py --set-password')
    from voice_watchdog import start as start_watchdog
    start_watchdog(ROOT)
    server=PanelServer((args.host,args.port))
    signal.signal(signal.SIGTERM,lambda *_:threading.Thread(target=server.shutdown,daemon=True).start())
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()

if __name__=='__main__':main()
