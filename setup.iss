[Setup]
AppName=SenchEmotes
AppVersion=0.2.0
DefaultDirName={autopf}\VODKA
DisableDirPage=no
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputBaseFilename=SenchEmotes-Setup
Compression=lzma2/fast
Uninstallable=no
DirExistsWarning=no
WizardStyle=modern
[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
[Files]
Source: "vise\*"; DestDir: "{tmp}\vise"; Flags: dontcopy recursesubdirs
Source: "payload\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs
[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var D,B,V:String; Code:Integer;
begin
 Result:='';
 D:=ExpandConstant('{app}');
 if not FileExists(D+'\vodka.exe') then begin Result:='Выберите папку с vodka.exe'; exit; end;
 if FileExists(D+'\scripts\sench_emotes.luau') then begin Result:='Отключите старый аудиопрототип sench_emotes.luau'; exit; end;
 B:=D+'\SenchEmotes-backup-'+GetDateTimeString('yyyymmdd-hhnnss','-',':');
 if not ForceDirectories(B) then begin Result:='Ошибка резервного копирования'; exit; end;
 if DirExists(D+'\scripts') then begin
 if not Exec(ExpandConstant('{sys}\robocopy.exe'),'"'+D+'\scripts" "'+B+'\scripts" /E /XJ /R:0 /W:0','',SW_HIDE,ewWaitUntilTerminated,Code) or (Code>=8) then begin Result:='Ошибка копирования scripts'; exit; end;
 end;
 if FileExists(D+'\plugins\vi-emotes-pose.asi') and not FileCopy(D+'\plugins\vi-emotes-pose.asi',B+'\vi-emotes-pose.asi',False) then begin Result:='Ошибка копирования ASI'; exit; end;
 ExtractTemporaryFiles('{tmp}\vise\*');
 V:=ExpandConstant('{tmp}\vise');
 if not Exec(ExpandConstant('{cmd}'),'/D /C Install-VISE.cmd /install "'+D+'"',V,SW_SHOW,ewWaitUntilTerminated,Code) or (Code<>0) or not FileExists(D+'\vise_core.dll') then Result:='Не удалось установить VISE';
end;