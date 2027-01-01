Unicode True
Name "Byte Glance"
OutFile "${OUTPUT_FILE}"
InstallDir "$LOCALAPPDATA\Programs\Byte Glance"
RequestExecutionLevel user
SetCompressor /SOLID lzma
BrandingText "Byte Glance"

!include "MUI2.nsh"
!include "x64.nsh"

!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\ByteGlance"
!define RUN_KEY "Software\Microsoft\Windows\CurrentVersion\Run"
!define MUI_ICON "byte-glance.ico"
!define MUI_UNICON "byte-glance.ico"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "$INSTDIR\ByteGlance.exe"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

VIProductVersion "${FILE_VERSION}"
VIAddVersionKey "ProductName" "Byte Glance"
VIAddVersionKey "FileDescription" "Byte Glance Installer"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "Byte Glance requires 64-bit Windows."
    Abort
  ${EndIf}
  SetRegView 64
  SetShellVarContext current
FunctionEnd

Section "Byte Glance"
  SetOutPath "$INSTDIR"
  File /r "${APP_DIR}\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"

  CreateDirectory "$SMPROGRAMS\Byte Glance"
  CreateShortcut "$SMPROGRAMS\Byte Glance\Byte Glance.lnk" "$INSTDIR\ByteGlance.exe" "" "$INSTDIR\ByteGlance.exe" 0

  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "Byte Glance"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\ByteGlance.exe"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
SectionEnd

Function un.onInit
  SetRegView 64
  SetShellVarContext current
FunctionEnd

Section "Uninstall"
  Delete "$SMPROGRAMS\Byte Glance\Byte Glance.lnk"
  RMDir "$SMPROGRAMS\Byte Glance"
  DeleteRegValue HKCU "${RUN_KEY}" "ByteGlance"
  DeleteRegKey HKCU "${UNINSTALL_KEY}"
  Delete "$INSTDIR\ByteGlance.exe"
  RMDir /r "$INSTDIR\_internal"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
