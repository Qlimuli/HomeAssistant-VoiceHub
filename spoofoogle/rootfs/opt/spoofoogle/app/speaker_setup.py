"""Authenticated UI setup jobs; privileged transport stays in the supervisor."""
import json,os,re,subprocess,sys,time,uuid
from pathlib import Path
from panel_data import atomic_json,read_json
from setup_store import locked
from speaker_ha_binding import BINDING_MESSAGES

TERMINAL={'ready','error','cancelled','interrupted'}
MESSAGES={
 'scanning':'Odświeżam wykrywanie głośnika w sieci.',
 'queued':'Przygotowanie zostało zlecone.', 'checking':'Sprawdzam urządzenie i zasoby instalacji.',
 'preparing_tls':'Sprawdzam i przygotowuję wspólne certyfikaty usług dla tej instalacji.',
 'binding':'Sprawdzam przypisanie do Home Assistant.', 'starting':'Uruchamiam lokalną obsługę urządzenia.',
 'awaiting_restart':'Brakuje własnej konfiguracji urządzenia. Rozpocznij etap pobrania przed jego restartem.',
 'starting_capture':'Przygotowuję ograniczone okno pobrania konfiguracji.',
 'capturing':'Odłącz głośnik na 10 sekund i podłącz ponownie. Gdy już się uruchomi, powiedz Hey Google i zadaj pytanie.',
 'awaiting_voice':'Powiedz Hey Google i zadaj krótkie pytanie przy tym głośniku.',
 'awaiting_voice_after_restart':'Gdy głośnik już się uruchomi, powiedz Hey Google i zadaj przy nim krótkie pytanie.',
 'awaiting_confirmation':'Odpowiedź została wysłana. Potwierdź, czy była słyszalna i nie było błędu.',
 'activating':'Włączam stałą obsługę głośnika.', 'ready':'Konfiguracja i test głośnika zostały potwierdzone.',
 'cancelled':'Przygotowanie anulowane.', 'interrupted':'Przygotowanie zostało przerwane. Możesz uruchomić je ponownie.'}
ERRORS={
 'capture_wait_hint':'Nie dotarło jeszcze żądanie OAuth. Jeśli głośnik już się uruchomił, powiedz Hey Google i zadaj krótkie pytanie podczas odliczania.',
 'needs_discovery':'Nie udało się ponownie wykryć tego głośnika. Sprawdź zasilanie i Google Home, ponów skanowanie i wybierz aktualny wpis.',
 'device_unreachable':'Głośnik nie odpowiada w LAN. Sprawdź zasilanie, konfigurację Google Home i aktualny adres IP, a następnie ponów skanowanie.',
 'capture_no_oauth':'Nie otrzymano żądania OAuth od głośnika. Sprawdź, czy po restarcie głośnik jest dostępny w Google Home i pod tym samym adresem IP.',
 'stop_before_mode_change':'Najpierw wyłącz obsługę głośnika, aby zmienić tryb HA.',
 'ha_mcp_missing':"Nie skonfigurowano połączenia z Home Assistant. Uzupełnij adres serwera MCP albo wybierz tryb bez Home Assistant.",
 'tls_bundle_required':'Uruchom automatyczne przygotowanie TLS w ustawieniach instalacji.',
 'tls_partial_installation':'Istnieje niekompletny zestaw TLS. Dotychczasowe pliki nie zostały zastąpione; sprawdź diagnostykę lub przywróć zestaw z kopii.',
 'tls_public_pin_mismatch':'Pobrany certyfikat CA ma inny odcisk. Przygotowanie zostało zatrzymane.',
 'tls_public_source_unavailable':'Nie można pobrać ani odczytać przypiętych publicznych certyfikatów CA.',
 'tls_public_chain_invalid':'Publiczny łańcuch CA nie przeszedł kontroli podpisów.',
 'tls_public_certificate_invalid':'Publiczny certyfikat CA ma nieprawidłowy format.',
 'tls_public_certificate_oversize':'Odpowiedź źródła publicznych certyfikatów jest za duża.',
 'tls_issuer_key_unavailable':'Nie udało się przygotować klucza wystawcy wymaganego przez profil zgodności Mini.',
 'issuer_key_required':'Brakuje materiału do utworzenia certyfikatów usług. Wgraj pełny zestaw TLS.',
 'invalid_tls_material':'Zestaw TLS nie jest spójny. Dotychczasowe pliki nie zostały zastąpione.',
 'tls_expired_or_not_yet_valid':'Zestaw TLS ma niewłaściwy termin ważności. Sprawdź zegar i zestaw instalacyjny.',
 's3_certificate_name_mismatch':'Certyfikat bazowy nie obejmuje wymaganej usługi S3.',
 'needs_ha':'Sprawdź połączenie MCP z HA, integrację Google Cast i przypisanie głośnika do pokoju.',
 'needs_public_config':'Brakuje zweryfikowanej publicznej konfiguracji rozruchowej w instalacji.',
 'google_not_allowed':'Do przygotowania tego urządzenia potrzebne jest jednorazowe pobranie własnej konfiguracji.',
 'capture_failed':'Nie udało się pobrać własnej odpowiedzi urządzenia. Sprawdź połączenie serwera i ponów przygotowanie.',
 'transport_failed':'Lokalny proces głośnika nie uruchomił się poprawnie. Sprawdź diagnostykę urządzenia.',
 'test_rejected':'Test nie został potwierdzony. Konfiguracja pozostaje zapisana; możesz powtórzyć test.',
 'timeout':'Minął czas przygotowania. Nie uruchomiono kolejnego pobrania z Google.',
 'voice_connection_missing':'Głośnik nie nawiązał połączenia głosowego z serwerem. Ponów sprawdzenie i wykonaj restart zasilania dopiero, gdy panel o niego poprosi.',
 'voice_audio_missing':'Połączenie głosowe działa, ale nie dotarło audio pytania. Sprawdź mikrofon i ponów test przy tym głośniku.',
 'voice_response_missing':'Audio dotarło, ale nie wysłano odpowiedzi. Sprawdź diagnostykę rozpoznawania i backendu AI.',
 'voice_reconnect_hint':'Nie dotarło jeszcze połączenie głosowe. Jeśli po pytaniu słyszysz „Something went wrong”, odłącz głośnik na 10 sekund, podłącz i po uruchomieniu ponów pytanie.',
 'identity_changed':'Tożsamość urządzenia zmieniła się. Wykryj je ponownie.',
 'setup_failed':'Przygotowanie nie powiodło się. Sprawdź konfigurację urządzenia i instalacji.'}

ERRORS.update(BINDING_MESSAGES)

def folder(root,key):
    if not isinstance(key,str) or not re.fullmatch('[a-f0-9]{16}',key):raise ValueError('Nieprawidłowy głośnik.')
    return Path(root).parent/'runtime/speaker_setup'/key

def alive(job):
    try:
        if os.name=='nt':os.kill(int(job['pid']),0);return True
        args=Path('/proc')/str(int(job['pid']))/'cmdline'
        parts=args.read_bytes().split(b'\0')
        return job['id'].encode() in parts and any(p.endswith(b'/speaker_setup_worker.py') for p in parts)
    except (OSError,ValueError,KeyError):return False

def requirements(profile,root):
    from device_bootstrap_profile import directory_for
    from setup_tls import cached_audit
    result={'tls':cached_audit(root)['ready'],'private_config':False,'public_config':False,'transport_test':False}
    try:
        directory=directory_for(profile,root)
        if directory is not None and (directory/'owned_oauth.metadata.json').is_file():
            from owned_oauth_data import load
            load(directory);result['private_config']=True
        own_config=directory is not None and ((directory/'device_baseconfig.metadata.json').is_file() or (directory/'public_baseconfig.metadata.json').is_file())
        if own_config:
            from device_bootstrap_profile import load
            load(profile,root);result['public_config']=True
        elif (Path(root)/'public_baseconfig.body.bin').is_file():
            from public_baseconfig import load
            load(Path(root)/'public_baseconfig.body.bin');result['public_config']=True
        from device_onboarding import transport_verified
        result['transport_test']=transport_verified(profile,root)
    except (ValueError,OSError,KeyError):result['invalid_config']=True
    return result

def mcp_configured(root):
    # The native HA add-on uses the Supervisor token; external MCP is optional.
    try:
        from ha_native import _token
        return bool(_token())
    except (ValueError,RuntimeError,OSError):
        return False

def status(root,key,profile=None):
    job=read_json(folder(root,key)/'state.json',{})
    if job and job.get('phase') not in TERMINAL and time.time()-job.get('updated',0)>20 and not alive(job):
        job={**job,'phase':'interrupted','message':MESSAGES['interrupted']}
    phase=job.get('phase');pending=(folder(root,key)/'command.json').exists()
    fields=('id','phase','message','updated','error_code','checks','remaining_seconds','google_requests','confirmed_at','restart_required')
    value={k:job[k] for k in fields if k in job}
    value['busy']=bool(job and phase not in TERMINAL)
    value['mcp_configured']=mcp_configured(root)
    value['actions']={'start':not value['busy'],'cancel':value['busy'],
                      'bootstrap':phase=='awaiting_restart' and not pending,
                      'confirm':phase=='awaiting_confirmation' and not pending}
    if profile:
        value['requirements']=requirements(profile,root)
        value['configuration_ready']=all(value['requirements'][k] for k in ('tls','private_config','public_config'))
        if phase=='ready' and not value['configuration_ready']:
            value.update(phase='needs_preparation',message='Konfiguracja instalacji lub urządzenia wymaga ponownego przygotowania.')
        if not job:
            value['phase']='existing' if value['configuration_ready'] else 'needs_preparation'
            value['message']='Konfiguracja rozruchowa jest zapisana.' if value['configuration_ready'] else 'Przygotuj własną konfigurację rozruchową tego urządzenia.'
    if not value['busy'] and not value['mcp_configured']:
        value['ha_notice']=ERRORS['ha_mcp_missing']
        if value.get('error_code') in ('needs_ha','ha_mcp_missing'):value['message']=ERRORS['ha_mcp_missing']
    return value

def start(root,speaker_id,allow_google,standalone=False):
    if type(standalone) is not bool:raise ValueError('Nieprawidłowy tryb HA.')
    if type(allow_google) is not bool:raise ValueError('Nieprawidłowe ustawienie pobierania konfiguracji.')
    from provisioning_control import paused
    if paused(root):raise ValueError('Obsługa jest wstrzymana na czas konfiguracji Google Home.')
    from speaker_registry import resolve
    from device_onboarding import manager_ready
    speaker=resolve(speaker_id,root)
    from local_room_ha import status as mapping_status
    mapping=mapping_status(root)
    if mapping['busy'] and any(row['key']==speaker['speaker_id'] for row in mapping.get('speakers',[])):
        raise ValueError('Trwa stosowanie mapowania HA. Poczekaj na zakończenie.')
    if speaker['driver']!='managed':raise ValueError('Najpierw przenieś starszy profil do wspólnego menedżera.')
    if not manager_ready(root):raise ValueError('Uruchom usługę menedżera głośników.')
    if speaker.get('status') in ('testing','starting','stopping','queued','restarting','address_changed'):raise ValueError('Najpierw zakończ poprzednią operację tego głośnika.')
    key=speaker['speaker_id'];directory=folder(root,key)
    with locked(root) as shared:
        for path in shared.glob('*/state.json'):
            other=read_json(path,{})
            if other.get('phase') not in TERMINAL and (alive(other) or time.time()-other.get('updated',0)<20):
                raise ValueError('Trwa już przygotowanie głośnika. Zakończ je lub anuluj.')
        directory.mkdir(parents=True,exist_ok=True)
        (directory/'command.json').unlink(missing_ok=True)
        ident=uuid.uuid4().hex;now=time.time()
        request={'id':ident,'key':key,'device_id':speaker['discovery_id'],'allow_google':allow_google,'standalone':standalone,'created':now}
        atomic_json(directory/'request.json',request)
        state={'id':ident,'phase':'queued','message':MESSAGES['queued'],'created':now,'updated':now,'pid':0}
        atomic_json(directory/'state.json',state)
        try:
            from speaker_setup_diagnostics import record
            record(root,key,state)
        except Exception:pass
        try:
            with open(directory/'worker.log','ab',buffering=0) as output:
                process=subprocess.Popen([sys.executable,'-u','-B',str(Path(root)/'speaker_setup_worker.py'),'--root',str(Path(root).resolve()),'--key',key,'--job',ident],stdin=subprocess.DEVNULL,stdout=output,stderr=output,start_new_session=True)
            # The worker waits until its PID is recorded before writing state.
            state['pid']=process.pid;atomic_json(directory/'state.json',state)
        except Exception:
            state.update(phase='error',message=ERRORS['setup_failed'],error_code='setup_failed',updated=time.time());atomic_json(directory/'state.json',state)
            try:
                from speaker_setup_diagnostics import record
                record(root,key,state)
            except Exception:pass
            raise
    return status(root,key)

def command(root,key,job_id,action):
    allowed={'bootstrap':'awaiting_restart','confirm':'awaiting_confirmation','reject':'awaiting_confirmation'}
    if action not in (*allowed,'cancel'):raise ValueError('Nieznana czynność przygotowania.')
    with locked(root):
        directory=folder(root,key);job=read_json(directory/'state.json',{})
        if job.get('id')!=job_id or job.get('phase') in TERMINAL:raise ValueError('Ten etap przygotowania nie jest już aktywny.')
        if action!='cancel' and job.get('phase')!=allowed[action]:raise ValueError('Etap zmienił się. Odśwież jego stan.')
        if action!='cancel' and (directory/'command.json').exists():raise ValueError('Polecenie już oczekuje na wykonanie.')
        atomic_json(directory/'command.json',{'id':job_id,'action':action,'at':time.time()})
    return status(root,key)

def api(data,root):
    if not isinstance(data,dict):raise ValueError('Nieprawidłowe żądanie przygotowania.')
    if data.get('action')=='start' and {'action','speaker_id','allow_google'}<=set(data) and not set(data)-{'action','speaker_id','allow_google','standalone'}:
        return {'setup':start(root,data['speaker_id'],data['allow_google'],data.get('standalone',False))}
    if set(data)=={'action','speaker_id','job_id'}:
        from speaker_registry import canonical_id
        return {'setup':command(root,canonical_id(data['speaker_id'],root),data['job_id'],data['action'])}
    raise ValueError('Nieprawidłowe pola przygotowania.')
