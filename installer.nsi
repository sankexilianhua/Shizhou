Unicode true
RequestExecutionLevel user
!include "MUI2.nsh"
!include "x64.nsh"
!define VERSION "0.1.1"
!define REGKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Shizhou"
Var PreviousDir
Var DirectoryHint
Name "拾周"
!ifdef SMOKE
    OutFile "build\smoke-setup.exe"
    InstallDir "$EXEDIR\smoke-app-011"
    !define DESKTOP_LINK "$INSTDIR\拾周.lnk"
    !define MENU_LINK "$INSTDIR\开始菜单-拾周.lnk"
!else
    OutFile "dist\拾周-Setup.exe"
    InstallDir "$LOCALAPPDATA\Programs\Shizhou"
    InstallDirRegKey HKCU "${REGKEY}" "InstallLocation"
    !define DESKTOP_LINK "$DESKTOP\拾周.lnk"
    !define MENU_LINK "$SMPROGRAMS\拾周.lnk"
!endif
Icon "shizhou.ico"
UninstallIcon "shizhou.ico"
!ifdef SMOKE
    SetCompress off
!else
    SetCompressor /SOLID lzma
!endif
BrandingText "拾周 · ${VERSION}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey ProductName "拾周"
VIAddVersionKey FileDescription "拾周安装程序"
VIAddVersionKey FileVersion "${VERSION}"
VIAddVersionKey LegalCopyright ""
!define MUI_ICON "shizhou.ico"
!define MUI_UNICON "shizhou.ico"
!define MUI_WELCOMEPAGE_TITLE "欢迎安装拾周"
!define MUI_WELCOMEPAGE_TEXT "接下来可以选择安装位置，并决定是否创建桌面快捷方式。拾周也会出现在开始菜单中。$\r$\n$\r$\n如果已安装，请先从系统托盘退出拾周。升级和卸载均保留个人数据。"
!insertmacro MUI_PAGE_WELCOME
!define MUI_DIRECTORYPAGE_TEXT_TOP "$DirectoryHint"
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE ValidateDirectory
!insertmacro MUI_PAGE_DIRECTORY
!define MUI_PAGE_HEADER_TEXT "安装选项"
!define MUI_PAGE_HEADER_SUBTEXT "确认快捷方式设置，然后点击「安装」。"
!define MUI_COMPONENTSPAGE_NODESC
!define MUI_COMPONENTSPAGE_TEXT_TOP "安装位置：$INSTDIR$\r$\n$\r$\n可返回上一步修改位置。取消勾选后将不保留拾周的桌面快捷方式。"
!define MUI_COMPONENTSPAGE_TEXT_COMPLIST "快捷方式设置："
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\Shizhou.exe"
!define MUI_FINISHPAGE_RUN_TEXT "启动拾周"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

!macro CheckClosed
    IfFileExists "$INSTDIR\Shizhou.exe" 0 ready
    retry:
    ClearErrors
    FileOpen $0 "$INSTDIR\Shizhou.exe" a
    IfErrors busy
    FileClose $0
    Goto ready
    busy:
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "请先从系统托盘退出拾周，再点重试。" /SD IDCANCEL IDRETRY retry
    SetErrorLevel 2
    Abort
    ready:
!macroend

Function ValidateDirectory
    System::Call 'kernel32::GetFullPathNameW(w "$INSTDIR", i ${NSIS_MAX_STRLEN}, w .r0, p 0) i .r1'
    ${If} $1 == 0
    ${OrIf} $1 >= ${NSIS_MAX_STRLEN}
        Goto invalid
    ${EndIf}
    StrCpy $INSTDIR $0
    ${If} ${FileExists} "$INSTDIR\*.*"
        GetFullPathName $INSTDIR "$INSTDIR"
    ${EndIf}
    ${If} $PreviousDir != ""
        ${If} $PreviousDir != $INSTDIR
            MessageBox MB_OK|MB_ICONEXCLAMATION "已安装在：$PreviousDir$\r$\n请沿用原目录升级。如需更换位置，请先卸载旧版，再运行本安装程序。卸载会保留个人数据。" /SD IDOK
            SetErrorLevel 3
            Abort
        ${EndIf}
        Return
    ${EndIf}
    ${If} $INSTDIR == ""
    ${OrIf} $INSTDIR == "$LOCALAPPDATA\Shizhou"
        Goto invalid
    ${EndIf}
    FindFirst $0 $1 "$INSTDIR\*"
    ${DoWhile} $1 != ""
        ${If} $1 != "."
        ${AndIf} $1 != ".."
            FindClose $0
            Goto invalid
        ${EndIf}
        FindNext $0 $1
    ${Loop}
    FindClose $0
    ClearErrors
    Return
    invalid:
    MessageBox MB_OK|MB_ICONEXCLAMATION "请选择空文件夹或新建一个拾周专用目录，例如 D:\Apps\Shizhou。请勿选择个人数据目录。" /SD IDOK
    SetErrorLevel 3
    Abort
FunctionEnd

Section "拾周主程序（含开始菜单快捷方式）"
    SectionIn RO
    Call ValidateDirectory
    !insertmacro CheckClosed
    ClearErrors
    SetOutPath "$INSTDIR"
    IfErrors unwritable
    GetTempFileName $0 "$INSTDIR"
    IfErrors unwritable
    Delete "$0"
    Goto writable
    unwritable:
    MessageBox MB_OK|MB_ICONSTOP "无法写入所选位置，请重新运行安装程序并选择当前用户有写入权限的文件夹。" /SD IDOK
    SetErrorLevel 4
    Abort
    writable:
    SetErrorLevel 0
    File /r "build\dist\Shizhou\*"
    WriteUninstaller "$INSTDIR\Uninstall.exe"
    CreateShortcut "${MENU_LINK}" "$INSTDIR\Shizhou.exe"
    !ifndef SMOKE
        WriteRegStr HKCU "${REGKEY}" "DisplayName" "拾周"
        WriteRegStr HKCU "${REGKEY}" "DisplayVersion" "${VERSION}"
        WriteRegStr HKCU "${REGKEY}" "DisplayIcon" "$INSTDIR\Shizhou.exe"
        WriteRegStr HKCU "${REGKEY}" "InstallLocation" "$INSTDIR"
        WriteRegStr HKCU "${REGKEY}" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
        WriteRegDWORD HKCU "${REGKEY}" "NoModify" 1
        WriteRegDWORD HKCU "${REGKEY}" "NoRepair" 1
    !endif
SectionEnd

Section "创建桌面快捷方式" DesktopSection
    CreateShortcut "${DESKTOP_LINK}" "$INSTDIR\Shizhou.exe"
SectionEnd

Section -Finalize
    ${IfNot} ${SectionIsSelected} ${DesktopSection}
    ${AndIf} $PreviousDir != ""
        Delete "${DESKTOP_LINK}"
    ${EndIf}
SectionEnd

Function .onInit
    ${IfNot} ${RunningX64}
        MessageBox MB_OK|MB_ICONSTOP "此版本需要 64 位 Windows。" /SD IDOK
        Abort
    ${EndIf}
    !ifdef SMOKE
        ReadEnvStr $PreviousDir "SHIZHOU_TEST_PREVIOUS"
    !else
        ReadRegStr $PreviousDir HKCU "${REGKEY}" "InstallLocation"
    !endif
    StrCpy $DirectoryHint "保留默认位置，或点击「浏览」选择其他磁盘上的专用文件夹，例如 D:\Apps\Shizhou。$\r$\n$\r$\n个人数据单独保存，不会随安装位置改变。"
    ${If} $PreviousDir != ""
    ${AndIf} ${FileExists} "$PreviousDir\Shizhou.exe"
        GetFullPathName $PreviousDir "$PreviousDir"
        StrCpy $DirectoryHint "已安装在：$PreviousDir$\r$\n请沿用原位置升级。若要更换位置，请先卸载旧版再安装，个人数据会保留。"
        ${IfNot} ${FileExists} "${DESKTOP_LINK}"
            !insertmacro UnselectSection ${DesktopSection}
        ${EndIf}
    ${Else}
        StrCpy $PreviousDir ""
    ${EndIf}
    !ifdef SMOKE
        ReadEnvStr $0 "SHIZHOU_TEST_DESKTOP"
        ${If} $0 == "0"
            !insertmacro UnselectSection ${DesktopSection}
        ${ElseIf} $0 == "1"
            !insertmacro SelectSection ${DesktopSection}
        ${EndIf}
    !endif
FunctionEnd

Section "Uninstall"
    !insertmacro CheckClosed
    Delete "${DESKTOP_LINK}"
    Delete "${MENU_LINK}"
    !ifndef SMOKE
        DeleteRegKey HKCU "${REGKEY}"
    !endif
    !include "build\uninstall-files.nsh"
    Delete "$INSTDIR\Uninstall.exe"
    RMDir "$INSTDIR"
SectionEnd
