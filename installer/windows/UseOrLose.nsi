; Use or Lose Windows installer.
; Compile-time VERSION, NUMERIC_VERSION, SOURCE_DIR, OUTPUT_DIR, and PAYLOAD_INCLUDE
; are supplied by installer/package.py and the distribution workflow.

Unicode true
RequestExecutionLevel admin
SetCompressor /SOLID lzma

!include "MUI2.nsh"
!include "LogicLib.nsh"

!ifndef VERSION
  !error "VERSION is required (for example /DVERSION=1.2.3)"
!endif
!ifndef NUMERIC_VERSION
  !error "NUMERIC_VERSION is required (for example /DNUMERIC_VERSION=1.2.3.0)"
!endif
!ifndef SOURCE_DIR
  !error "SOURCE_DIR is required and must point to the verified PyInstaller bundle"
!endif
!ifndef OUTPUT_DIR
  !error "OUTPUT_DIR is required"
!endif
!ifndef PAYLOAD_INCLUDE
  !error "PAYLOAD_INCLUDE is required (installer/package.py nsis-payload)"
!endif
!include "${PAYLOAD_INCLUDE}"

; These checks complement package.py's pyproject-driven full validation and
; make a direct NSIS invocation fail clearly for the core applications.
!if ! /FileExists "${SOURCE_DIR}\use-or-lose.exe"
  !error "Required use-or-lose CLI is missing from SOURCE_DIR"
!endif
!if ! /FileExists "${SOURCE_DIR}\use-or-lose-mcp.exe"
  !error "Required Use or Lose MCP executable is missing from SOURCE_DIR"
!endif
!if ! /FileExists "${SOURCE_DIR}\UseOrLoseCalendar.exe"
  !error "Required Use or Lose Calendar executable is missing from SOURCE_DIR"
!endif
!if ! /FileExists "${SOURCE_DIR}\UseOrLoseAnalytics.exe"
  !error "Required Use or Lose Analytics executable is missing from SOURCE_DIR"
!endif

!define PRODUCT_NAME "Use or Lose"
!define PRODUCT_PUBLISHER "Joshua Guthrie"
!define PRODUCT_URL "https://www.westmouthbay.com/UseOrLose-application/"
!define PRODUCT_REG_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Use or Lose"
!define OWNERSHIP "UseOrLose-exact-payload-v1"
!define MUI_ABORTWARNING
!define MUI_ICON "..\..\assets\use-or-lose-icon.ico"
!define MUI_UNICON "..\..\assets\use-or-lose-icon.ico"

Name "${PRODUCT_NAME} ${VERSION}"
OutFile "${OUTPUT_DIR}\UseOrLose-Setup-${VERSION}-Windows-x64.exe"
InstallDir "$PROGRAMFILES64\UseOrLose"
BrandingText "Use or Lose"

VIProductVersion "${NUMERIC_VERSION}"
VIAddVersionKey /LANG=1033 "ProductName" "${PRODUCT_NAME}"
VIAddVersionKey /LANG=1033 "ProductVersion" "${VERSION}"
VIAddVersionKey /LANG=1033 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=1033 "CompanyName" "${PRODUCT_PUBLISHER}"
VIAddVersionKey /LANG=1033 "Comments" "${PRODUCT_URL}"
VIAddVersionKey /LANG=1033 "FileDescription" "Use or Lose Setup"
VIAddVersionKey /LANG=1033 "LegalCopyright" "MIT License"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_UNPAGE_FINISH
!insertmacro MUI_LANGUAGE "English"

!macro Refuse REASON
  DetailPrint "${REASON}"
  MessageBox MB_OK|MB_ICONSTOP "${REASON}" /SD IDOK
  SetErrorLevel 2
  Abort
!macroend

!macro CheckDirectory DIRECTORY_SCOPE PATH
  Push "${PATH}"
  Call ${DIRECTORY_SCOPE}CheckDirectory
!macroend

!macro CheckVacant PATH
  Push "${PATH}"
  Call CheckVacant
!macroend

; Only the normal protected location is supported. Reject a /D override and
; reparse points before any payload, registry or shortcut changes. All payload
; parents are checked in ancestor-first order by the generated include.
!macro CheckDirectories PREFIX
  Function ${PREFIX}CheckDirectory
    Exch $0
    Push $1
    Push $2
    System::Call 'kernel32::GetFileAttributesW(w r0) i .r1 ?e'
    Pop $2
    ${If} $1 != -1
      IntOp $1 $1 & 0x410
      ${If} $1 != 0x10
        !insertmacro Refuse "Not a regular directory: $0"
      ${EndIf}
    ${Else}
      ; Only ERROR_FILE_NOT_FOUND and ERROR_PATH_NOT_FOUND mean absent.
      ${If} $2 != 2
      ${AndIf} $2 != 3
        !insertmacro Refuse "Cannot verify directory: $0"
      ${EndIf}
    ${EndIf}
    Pop $2
    Pop $1
    Pop $0
  FunctionEnd

  Function ${PREFIX}CheckLocation
    ${If} $INSTDIR != "$PROGRAMFILES64\UseOrLose"
      !insertmacro Refuse "Use or Lose setup supports only the normal Program Files location."
    ${EndIf}
    !insertmacro CheckDirectory "${PREFIX}" "$PROGRAMFILES64"
    !insertmacro CheckDirectory "${PREFIX}" "$INSTDIR"
    !insertmacro CheckDirectory "${PREFIX}" "$SMPROGRAMS\Use or Lose"
    !insertmacro CheckPayloadDirectories "${PREFIX}"
  FunctionEnd
!macroend
!insertmacro CheckDirectories ""
!insertmacro CheckDirectories "un."

Function CheckVacant
  Exch $0
  Push $1
  Push $2
  System::Call 'kernel32::GetFileAttributesW(w r0) i .r1 ?e'
  Pop $2
  ${If} $1 != -1
    !insertmacro Refuse "Setup will not replace an unowned file or directory: $0"
  ${EndIf}
  ${If} $2 != 2
  ${AndIf} $2 != 3
    !insertmacro Refuse "Cannot verify the destination: $0"
  ${EndIf}
  Pop $2
  Pop $1
  Pop $0
FunctionEnd

!macro RemoveShortcuts
  Delete "$DESKTOP\Use or Lose Calendar.lnk"
  Delete "$SMPROGRAMS\Use or Lose\Use or Lose Calendar.lnk"
  Delete "$SMPROGRAMS\Use or Lose\Use or Lose Analytics.lnk"
  Delete "$SMPROGRAMS\Use or Lose\Uninstall Use or Lose.lnk"
  RMDir "$SMPROGRAMS\Use or Lose"
!macroend

Section "Use or Lose application files" SEC_CORE
  SectionIn RO
  SetShellVarContext all
  SetRegView 64

  Call CheckLocation
  ReadRegStr $0 HKLM "${PRODUCT_REG_KEY}" "Ownership"
  ReadRegStr $1 HKLM "${PRODUCT_REG_KEY}" "InstallLocation"
  ${If} $0 == "${OWNERSHIP}"
  ${AndIf} $1 == $INSTDIR
    ; The previous uninstaller knows its exact file list, including files not
    ; present in this build. Do not run legacy or custom-path uninstallers.
    System::Call 'kernel32::GetFileAttributesW(w "$INSTDIR\Uninstall.exe") i .r0'
    IntOp $0 $0 & 0x410
    ${If} $0 != 0
      !insertmacro Refuse "Cannot verify the previous Use or Lose uninstaller."
    ${EndIf}
    ClearErrors
    ExecWait '"$INSTDIR\Uninstall.exe" /S _?=$INSTDIR' $0
    ${If} ${Errors}
    ${OrIf} $0 != 0
      !insertmacro Refuse "Could not remove the previous Use or Lose payload. Close the application and retry."
    ${EndIf}
    Delete "$INSTDIR\Uninstall.exe"
  ${Else}
    ${If} ${FileExists} "$INSTDIR\."
      ClearErrors
      FindFirst $0 $1 "$INSTDIR\*"
      ${If} ${Errors}
        !insertmacro Refuse "Cannot verify that the destination is empty."
      ${EndIf}
      ${DoWhile} $1 != ""
        ${If} $1 != "."
        ${AndIf} $1 != ".."
          FindClose $0
          !insertmacro Refuse "The destination is not empty and is not owned by this installer. No files were changed."
        ${EndIf}
        FindNext $0 $1
      ${Loop}
      FindClose $0
    ${EndIf}
  ${EndIf}

  ; On upgrade, keep unrelated files, including anything in the runtime
  ; directories. If an unrelated file collides with new payload, refuse it.
  Call CheckLocation
  !insertmacro CheckPayloadSlots
  !insertmacro CheckVacant "$INSTDIR\Uninstall.exe"
  SetOverwrite off
  ClearErrors
  !insertmacro InstallPayload
  ${If} ${Errors}
    !insertmacro Refuse "Could not write the Use or Lose application payload."
  ${EndIf}
  SetOutPath "$INSTDIR"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  ${If} ${Errors}
    !insertmacro Refuse "Could not write the Use or Lose uninstaller."
  ${EndIf}

  ; The stable registry key is reused across releases, so Windows Installed
  ; Apps treats upgrades as the same product. QuietUninstallString enables
  ; management tools to perform the same unattended uninstall tested in CI.
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "DisplayName" "${PRODUCT_NAME}"
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "Publisher" "${PRODUCT_PUBLISHER}"
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "URLInfoAbout" "${PRODUCT_URL}"
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "HelpLink" "${PRODUCT_URL}"
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "Ownership" "${OWNERSHIP}"
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "DisplayIcon" "$INSTDIR\UseOrLoseCalendar.exe"
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKLM "${PRODUCT_REG_KEY}" "NoModify" 1
  WriteRegDWORD HKLM "${PRODUCT_REG_KEY}" "NoRepair" 1

  CreateDirectory "$SMPROGRAMS\Use or Lose"
  CreateShortcut "$SMPROGRAMS\Use or Lose\Use or Lose Calendar.lnk" \
    "$INSTDIR\UseOrLoseCalendar.exe" "" \
    "$INSTDIR\UseOrLoseCalendar.exe"
  CreateShortcut "$SMPROGRAMS\Use or Lose\Use or Lose Analytics.lnk" \
    "$INSTDIR\UseOrLoseAnalytics.exe" "" \
    "$INSTDIR\UseOrLoseAnalytics.exe"
  CreateShortcut "$SMPROGRAMS\Use or Lose\Uninstall Use or Lose.lnk" "$INSTDIR\Uninstall.exe"
SectionEnd

Section /o "Desktop shortcut" SEC_DESKTOP
  SetShellVarContext all
  ; Optional in the wizard and omitted by default during /S installation.
  CreateShortcut "$DESKTOP\Use or Lose Calendar.lnk" \
    "$INSTDIR\UseOrLoseCalendar.exe" "" \
    "$INSTDIR\UseOrLoseCalendar.exe"
SectionEnd

LangString DESC_SEC_CORE ${LANG_ENGLISH} "Install Use or Lose and all packaged companion applications."
LangString DESC_SEC_DESKTOP ${LANG_ENGLISH} "Create a public Desktop shortcut for Use or Lose Calendar."
!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SEC_CORE} $(DESC_SEC_CORE)
  !insertmacro MUI_DESCRIPTION_TEXT ${SEC_DESKTOP} $(DESC_SEC_DESKTOP)
!insertmacro MUI_FUNCTION_DESCRIPTION_END

Section "Uninstall"
  SetShellVarContext all
  SetRegView 64
  Call un.CheckLocation
  ReadRegStr $0 HKLM "${PRODUCT_REG_KEY}" "Ownership"
  ReadRegStr $1 HKLM "${PRODUCT_REG_KEY}" "InstallLocation"
  ${If} $0 != "${OWNERSHIP}"
  ${OrIf} $1 != $INSTDIR
    !insertmacro Refuse "This directory is not registered as an owned Use or Lose installation."
  ${EndIf}
  SetOutPath "$PROGRAMFILES64"
  ClearErrors
  !insertmacro RemovePayloadFiles
  ${If} ${Errors}
    !insertmacro Refuse "Could not remove the Use or Lose application payload. Close the application and retry."
  ${EndIf}
  !insertmacro RemovePayloadDirectories
  !insertmacro RemoveShortcuts
  DeleteRegKey HKLM "${PRODUCT_REG_KEY}"

  ; With _?= the upgrading installer deletes Uninstall.exe after ExecWait.
  ; In a normal uninstall NSIS runs a temporary copy, so this removes it here.
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  SetErrorLevel 0
SectionEnd
