; Instalador do Agents Dashboard. Quem chama é o installer/construir.py, com /DVersao, /DPasta e /DWebView2.
; /DTeste gera uma versão de prova: outro nome, outra porta e outra pasta de dados.
#ifdef Teste
  #define Nome "Agents Dashboard (prova)"
  #define Id "AgentsDashboardProva"
  #define Porta "--porta 51666 "
  #define Compressao "lzma2/fast"
#else
  #define Nome "Agents Dashboard"
  #define Id "AgentsDashboard"
  #define Porta ""
  #define Compressao "lzma2/normal"
#endif
#define Protocolo LowerCase(Id)
#define Exe "AgentsDashboard.exe"
#define PythonDll "python314.dll"
#if !FileExists(Pasta + "\python\" + PythonDll)
  #error O Python incluido mudou de versao: acerte o PythonDll
#endif

[Setup]
AppId={#Id}
AppName={#Nome}
AppVersion={#Versao}
AppVerName={#Nome} {#Versao}
AppPublisher=Agents Dashboard
AppPublisherURL=https://github.com/Delwser/AgentsDashboard
VersionInfoVersion={#Versao}
; só para a pessoa que instala: nunca pede administrador
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#Id}
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableWelcomePage=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
SetupIconFile={#Pasta}\desktop\icones\AgentsDashboard.ico
UninstallDisplayIcon={app}\{#Exe}
UninstallDisplayName={#Nome}
OutputBaseFilename={#Id}-Setup-{#Versao}
Compression={#Compressao}
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
WizardStyle=modern
ShowLanguageDialog=no
; quem fecha o programa é o PrepareToInstall, que também cuida dos agentes
CloseApplications=no
; o iniciador olha este nome para não mexer numa atualização que está acontecendo
SetupMutex=AgentsDashboardSetup

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "atalho"; Description: "Criar um ícone na área de trabalho"
Name: "iniciar"; Description: "Iniciar com o Windows (fica só perto do relógio)"; Flags: unchecked

[Files]
Source: "{#Pasta}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#WebView2}"; DestDir: "{tmp}"; DestName: "webview2.exe"; Flags: deleteafterinstall; Check: FaltaWebView2

[Icons]
Name: "{autoprograms}\{#Nome}"; Filename: "{app}\{#Exe}"; Parameters: "{#Porta}"; AppUserModelID: "{#Id}"
Name: "{autodesktop}\{#Nome}"; Filename: "{app}\{#Exe}"; Parameters: "{#Porta}"; AppUserModelID: "{#Id}"; Tasks: atalho; Check: QuerAtalho

[Registry]
Root: HKCU; Subkey: "Software\Classes\{#Protocolo}"; ValueType: string; ValueData: "URL:{#Nome}"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\{#Protocolo}"; ValueType: string; ValueName: "URL Protocol"; ValueData: ""
Root: HKCU; Subkey: "Software\Classes\{#Protocolo}\DefaultIcon"; ValueType: string; ValueData: "{app}\{#Exe},0"
Root: HKCU; Subkey: "Software\Classes\{#Protocolo}\shell\open\command"; ValueType: string; ValueData: """{app}\{#Exe}"" {#Porta}""%1"""
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#Id}"; ValueData: """{app}\{#Exe}"" {#Porta}--relogio"; Tasks: iniciar
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "{#Id}"; Flags: deletevalue; Tasks: not iniciar

[Run]
Filename: "{tmp}\webview2.exe"; Parameters: "/silent /install"; StatusMsg: "Instalando o WebView2, da Microsoft (precisa de internet)..."; Check: FaltaWebView2
Filename: "{app}\{#Exe}"; Parameters: "{#Porta}"; Description: "Abrir o {#Nome}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; as vozes são grandes e podem ser baixadas de novo: não são dados da pessoa
Type: filesandordirs; Name: "{localappdata}\{#Id}\voz-natural"
Type: filesandordirs; Name: "{localappdata}\{#Id}\voz-leve"
Type: filesandordirs; Name: "{localappdata}\{#Id}\voz-precisa"
Type: filesandordirs; Name: "{localappdata}\{#Id}\voz-placa"
Type: filesandordirs; Name: "{app}\anterior"
Type: filesandordirs; Name: "{app}\lixo"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\backend"
Type: filesandordirs; Name: "{app}\desktop"
#ifdef Teste
Type: files; Name: "{app}\PROVA"
#endif

[Code]
const
  WV2 = 'Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  { everything the program has in its folder; a test compares it with what construir.py makes }
  PARTES = 'python|backend|frontend|desktop|email-agent|models|licencas|PROGRAMA|PROVA|AgentsDashboard.exe';

var
  App: String;        { empty until the installer starts changing things }
  Instalou: Boolean;

{ The program's own "Atualizar" button calls with /ATUALIZAR=<folder>: it opens again at the end, whatever
  happens, and reads there why it did not work. }
function PastaDoPedido: String;
begin
  Result := ExpandConstant('{param:ATUALIZAR}');
end;

{ An update does not bring back an icon the person deleted }
function QuerAtalho: Boolean;
begin
  Result := (PastaDoPedido = '') or FileExists(ExpandConstant('{autodesktop}\{#Nome}.lnk'));
end;

function Mover(De, Para: String): Boolean;
var
  I: Integer;
begin
  for I := 1 to 20 do begin
    Result := RenameFile(De, Para);
    if Result then exit;
    Sleep(500);
  end;
end;

procedure Apagar(Alvo: String);
begin
  if DirExists(Alvo) then DelTree(Alvo, True, True, True) else DeleteFile(Alvo);
end;

{ Puts the old version back in its place. Also used for what an interrupted update left behind. }
procedure Devolver;
var
  Lista: TArrayOfString;
  I: Integer;
begin
  if not DirExists(App + '\anterior') then exit;
  Lista := StringSplit(PARTES, ['|'], stExcludeEmpty);
  for I := 0 to GetArrayLength(Lista) - 1 do
    if FileOrDirExists(App + '\anterior\' + Lista[I]) then begin
      Apagar(App + '\' + Lista[I]);
      if not Mover(App + '\anterior\' + Lista[I], App + '\' + Lista[I]) then exit;  { stays there for the next try }
    end;
  RemoveDir(App + '\anterior');
end;

{ Puts the version that is here aside, so nothing of it mixes with the new one and it can come back.
  Renaming is immediate and fails if something is in use. The .exe is only copied: whoever clicks on it
  meanwhile gets an answer. }
function Guardar: Boolean;
var
  Lista: TArrayOfString;
  I: Integer;
begin
  DelTree(App + '\lixo', True, True, True);
  Result := True;
  if not DirExists(App + '\python') then exit;  { nothing installed here }
  Result := CreateDir(App + '\anterior');
  Lista := StringSplit(PARTES, ['|'], stExcludeEmpty);
  for I := 0 to GetArrayLength(Lista) - 1 do
    if Result and FileOrDirExists(App + '\' + Lista[I]) then
      if Lista[I] = '{#Exe}' then
        Result := CopyFile(App + '\{#Exe}', App + '\anterior\{#Exe}', False)
      else
        Result := Mover(App + '\' + Lista[I], App + '\anterior\' + Lista[I]);
  if not Result then Devolver;
end;

function FaltaWebView2: Boolean;
var
  V: String;
begin
  Result := not ((RegQueryStringValue(HKLM32, 'SOFTWARE\' + WV2, 'pv', V) or
                  RegQueryStringValue(HKCU, 'Software\' + WV2, 'pv', V)) and (V <> '') and (V <> '0.0.0.0'));
end;

function Chamar(Opcao: String): Boolean;
var
  R: Integer;
begin
  Result := Exec(ExpandConstant('{app}\{#Exe}'), '{#Porta}' + Opcao, '', SW_HIDE, ewWaitUntilTerminated, R) and (R = 0);
end;

function EmUso(Arquivo: String): Boolean;
var
  F: TFileStream;
begin
  Result := False;
  if not FileExists(ExpandConstant(Arquivo)) then exit;
  try
    F := TFileStream.Create(ExpandConstant(Arquivo), fmOpenReadWrite);
    F.Free;
  except
    Result := True;
  end;
end;

{ Closes the program and the agents that use its Python. True only if nothing runs from its folder: every
  process of that Python, or of an agent's .venv made from it, keeps python314.dll loaded, and Windows
  refuses to open a loaded file for writing. Nothing is changed by the check. }
function Fechou: Boolean;
var
  I: Integer;
begin
  if FileExists(ExpandConstant('{app}\{#Exe}')) then Chamar('--sair');
  for I := 1 to 20 do begin
    Result := not (EmUso('{app}\{#Exe}') or EmUso('{app}\python\python.exe') or EmUso('{app}\python\pythonw.exe') or
                   EmUso('{app}\python\{#PythonDll}'));
    if Result then exit;
    Sleep(500);
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  App := ExpandConstant('{app}');
  Devolver;
  if not Fechou or not Guardar then
    Result := 'O {#Nome}, ou um agente que usa o Python dele, ainda está aberto. Feche-o (no Gerenciador de Tarefas ele aparece como Python) e tente de novo. Nada foi mudado.';
  if (Result <> '') and DirExists(PastaDoPedido) then
    SaveStringsToUTF8File(PastaDoPedido + '\motivo.txt', [Result], False);
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo, MemoComponentsInfo,
  MemoGroupInfo, MemoTasksInfo: String): String;
begin
  Result := '';
  if FileExists(ExpandConstant('{app}\{#Exe}')) then
    Result := 'Atualização:' + NewLine + Space + 'O programa será fechado, junto com os agentes que usam o Python dele.' +
      NewLine + Space + 'Seus agentes, tarefas e contas continuam como estão.' + NewLine + NewLine;
  Result := Result + MemoTasksInfo;
end;

procedure CurStepChanged(Passo: TSetupStep);
begin
  if Passo <> ssPostInstall then exit;
#ifdef Teste
  { backend/paths.py uses another data folder when this file is here }
  SaveStringToFile(ExpandConstant('{app}\PROVA'), '', False);
#endif
  Instalou := True;
  { until 2.5 the voice model came inside the program; now it is downloaded and stays with the person's data }
  if DirExists(App + '\anterior\models\voz-small') and not DirExists(ExpandConstant('{localappdata}\{#Id}\voz-leve')) then begin
    ForceDirectories(ExpandConstant('{localappdata}\{#Id}'));
    Mover(App + '\anterior\models\voz-small', ExpandConstant('{localappdata}\{#Id}\voz-leve'));
  end;
  { renamed first: half of an anterior/ must never be taken for a version to go back to }
  if DirExists(App + '\anterior') and Mover(App + '\anterior', App + '\lixo') then DelTree(App + '\lixo', True, True, True);
end;

procedure DeinitializeSetup;
var
  R: Integer;
begin
  if App = '' then exit;
  if not Instalou then Devolver;
  if PastaDoPedido <> '' then Exec(App + '\{#Exe}', '{#Porta}', '', SW_SHOWNORMAL, ewNoWait, R);
end;

procedure CurUninstallStepChanged(Passo: TUninstallStep);
begin
  if Passo = usAppMutexCheck then begin
    if not Fechou then begin
      SuppressibleMsgBox('O {#Nome}, ou um agente que usa o Python dele, ainda está aberto. Feche-o (no Gerenciador de Tarefas ele aparece como Python) e tente de novo. Nada foi removido.',
        mbError, MB_OK, IDOK);
      Abort;
    end;
  end else if Passo = usUninstall then begin
    { a silent uninstall never asks and keeps everything: data is only deleted by someone who read the question }
    if not UninstallSilent then if SuppressibleMsgBox('Apagar também seus agentes, tarefas e contas de e-mail do programa?' + #13#10#13#10 +
        'As senhas dessas contas saem do Cofre do Windows. Se você usa a mesma conta no modo navegador, vai precisar da senha de novo lá.' + #13#10#13#10 +
        'Escolha Não para guardar tudo para uma próxima instalação.',
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
      if not Chamar('--apagar-dados') then
        MsgBox('Alguns dados não puderam ser apagados. Eles estão em ' + ExpandConstant('{localappdata}\{#Id}') + '.', mbError, MB_OK);
    RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', '{#Id}');
  end;
end;
