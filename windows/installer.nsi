Unicode True
Target amd64-unicode
RequestExecutionLevel user
ManifestSupportedOS all
Name "Tailor Hub"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\TailorHub"
SetCompressor /SOLID lzma
SetDateSave off
AllowSkipFiles off
ShowInstDetails nevershow
ShowUninstDetails nevershow

!include "MUI2.nsh"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\TailorHub"

!define MUI_WELCOMEPAGE_TEXT "Install Tailor Hub for your Windows account.$\r$\n$\r$\nBefore updating, close the Tailor Hub server window and back up the folder that holds your shop data and settings.$\r$\n$\r$\n$LOCALAPPDATA\TailorHub\data"
!define MUI_FINISHPAGE_TEXT "Open Tailor Hub from your desktop or Start menu. Keep the server window open while you work. Press Ctrl+C in that window to stop.$\r$\n$\r$\nOn first launch, provide the device ID shown in your browser to your license provider."
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!define MUI_UNCONFIRMPAGE_TEXT_TOP "Close the Tailor Hub server window before uninstalling. Shop files and settings will remain in $LOCALAPPDATA\TailorHub\data."
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

; Only replace dedicated program folders. Never recursively remove the install root.
Section "Tailor Hub"
    SetShellVarContext current
    StrCpy $INSTDIR "$LOCALAPPDATA\TailorHub"
    SetOutPath "$INSTDIR"
    CreateDirectory "$INSTDIR\data"

    IfFileExists "$INSTDIR\app.old\*.*" conflict
    IfFileExists "$INSTDIR\app.new\*.*" conflict
    IfFileExists "$INSTDIR\app\*.*" 0 unpack
    IfFileExists "$INSTDIR\app\customer.pyc" 0 conflict

  unpack:
    SetOutPath "$INSTDIR\app.new"
    File /r "${PAYLOAD}/*"
    SetOutPath "$INSTDIR"

    IfFileExists "$INSTDIR\app\customer.pyc" 0 activate
    ClearErrors
    Rename "$INSTDIR\app" "$INSTDIR\app.old"
    IfErrors busy

  activate:
    ClearErrors
    Rename "$INSTDIR\app.new" "$INSTDIR\app"
    IfErrors 0 installed
    IfFileExists "$INSTDIR\app.old\customer.pyc" 0 busy
    Rename "$INSTDIR\app.old" "$INSTDIR\app"

  busy:
    RMDir /r "$INSTDIR\app.new"
    MessageBox MB_OK|MB_ICONSTOP "Close Tailor Hub and retry the installation." /SD IDOK
    Abort

  conflict:
    MessageBox MB_OK|MB_ICONSTOP "There are unexpected program folders in $INSTDIR. Preserve the data folder and contact support." /SD IDOK
    Abort

  installed:
    IfFileExists "$INSTDIR\app.old\customer.pyc" 0 +2
    RMDir /r "$INSTDIR\app.old"
    WriteUninstaller "$INSTDIR\Uninstall.exe"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "Tailor Hub"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
    WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
    WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1

    ; NSIS uses the current output path as the shortcut working directory.
    SetOutPath "$INSTDIR\app"
    CreateShortCut "$SMPROGRAMS\Tailor Hub.lnk" "$INSTDIR\app\python.exe" "-B customer.pyc"
    CreateShortCut "$DESKTOP\Tailor Hub.lnk" "$INSTDIR\app\python.exe" "-B customer.pyc"
SectionEnd

Section "Uninstall"
    SetShellVarContext current
    StrCpy $INSTDIR "$LOCALAPPDATA\TailorHub"
    SetOutPath "$INSTDIR"
    IfFileExists "$INSTDIR\app\customer.pyc" 0 cleanup
    ClearErrors
    Rename "$INSTDIR\app" "$INSTDIR\app.old"
    IfErrors 0 remove
    MessageBox MB_OK|MB_ICONSTOP "Close Tailor Hub before uninstalling." /SD IDOK
    Abort
  remove:
    RMDir /r "$INSTDIR\app.old"
  cleanup:
    Delete "$SMPROGRAMS\Tailor Hub.lnk"
    Delete "$DESKTOP\Tailor Hub.lnk"
    DeleteRegKey HKCU "${UNINSTALL_KEY}"
    Delete "$INSTDIR\Uninstall.exe"
SectionEnd
