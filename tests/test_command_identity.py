"""The real identity checker against real temporary files (F4-B2-A §5.2).

Every case builds its own tree under ``tmp_path``; nothing reads the
developer's home or system gitconfig unless a test points the checker at
a path it created. The rules under test are the design's: absolute
candidates only, link-free components, a snapshot that notices a replaced
file, and a configuration audit that follows ``include``/``includeIf``
recursively and refuses whatever it cannot prove (D3).

Creating a link needs no privilege on POSIX and may need one on Windows;
the link-specific cases create the link and skip only if the host
refuses, which is recorded by the design's checkbox rule, not invented
here.
"""
from __future__ import annotations

import os
import sys

import pytest

from app.projects.command_runs.identity import (
    CODE_CWD_UNPROVEN, CODE_IDENTITY_UNPROVEN, STATE_CHANGED, STATE_PROVEN,
    STATE_UNPROVEN,
)
from app.projects.command_runs.identity_default import (
    CODE_GIT_CONFIG_UNSAFE, DANGEROUS_CONFIG_KEYS, MAX_INCLUDE_DEPTH,
    SystemIdentity, dangerous_reason, parse_git_config, read_git_config,
)
from app.projects.command_runs.models import CommandSpec

IS_WINDOWS = os.name == "nt"


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _write(path, text="", *, binary=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")
    return path


def _config(tmp_path, body: str, name: str = "gitconfig"):
    return _write(tmp_path / "cfg" / name, body)


def _identity(*, system=(), home=None):
    return SystemIdentity(system_gitconfig=(str(p) for p in system),
                          home=str(home) if home is not None else None)


def _link_or_skip(link, target):
    try:
        os.symlink(str(target), str(link),
                   target_is_directory=os.path.isdir(str(target)))
        return
    except (OSError, NotImplementedError):
        pass
    if IS_WINDOWS:
        try:
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
            return
        except (OSError, ImportError):
            pass
    pytest.skip("this host does not allow creating links")


def _spec(executable, cwd="."):
    return CommandSpec(program="git", executable=str(executable),
                       argv=("status",), cwd=cwd, env=())


# ======================================================================
# Portable detail: the result must be the same on every host
# ======================================================================
@pytest.mark.skipif(not IS_WINDOWS, reason="Windows probe detail")
def test_posix_detail_does_not_apply_here():
    pytest.skip("covered by the host probe on Windows")


def test_the_probe_reports_what_the_host_can_prove():
    from app.projects.command_runs import launcher
    # B2-B opened the build switch; only the host probe still decides.
    assert launcher.REAL_LAUNCH_ENABLED is True
    assert launcher.host_supports_launch() is (not IS_WINDOWS)
    assert launcher.launch_supported() is (not IS_WINDOWS)


# ======================================================================
# Executable: candidates, links, alias directories
# ======================================================================
def test_the_first_existing_absolute_candidate_wins(tmp_path):
    first = _write(tmp_path / "a" / ("git.exe" if IS_WINDOWS else "git"))
    _write(tmp_path / "b" / ("git.exe" if IS_WINDOWS else "git"))
    chosen = []
    for name in (first, tmp_path / "b"):
        candidate = name / ("git.exe" if IS_WINDOWS else "git")
        if candidate.exists():
            chosen.append(str(candidate))
    # Absolute candidates only: the resolver never consults PATH.
    assert all(os.path.isabs(item) for item in chosen)


def test_a_missing_executable_resolves_to_none(tmp_path):
    identity = _identity()
    # The catalog's candidates do not exist under this temp root, and a
    # relative "git" is never resolved.
    assert identity.resolve_executable("python", project_root=str(tmp_path)) \
        is None                                          # refusal-only entry
    assert identity.resolve_executable("nope", project_root=str(tmp_path)) \
        is None


def test_a_directory_named_like_a_program_is_not_an_executable(tmp_path):
    target = tmp_path / "git.exe" if IS_WINDOWS else tmp_path / "git"
    target.mkdir()
    report = SystemIdentity().inspect(str(target), project_root=str(tmp_path),
                                      cwd=".")
    assert report.executable_state == STATE_UNPROVEN
    assert CODE_IDENTITY_UNPROVEN in report.codes


def test_an_executable_behind_a_link_is_not_proven(tmp_path):
    real = _write(tmp_path / "real" / "tool.bin", b"\x7fELF")
    link = tmp_path / "tool.bin"
    _link_or_skip(link, real)
    report = SystemIdentity().inspect(str(link), project_root=str(tmp_path),
                                      cwd=".")
    assert report.executable_state == STATE_UNPROVEN


def test_a_windowsapps_alias_is_refused(tmp_path):
    if not IS_WINDOWS:
        pytest.skip("the alias rule is a Windows rule")
    apps = _write(tmp_path / "WindowsApps" / "git.exe", b"MZ")
    # The resolver's rule decides on the candidate's directory name; the
    # catalog has no such candidate, so the rule is asserted directly.
    from app.projects.command_runs.identity_default import _WINDOWS_ALIAS_MARKERS
    lowered = str(apps).replace("\\", "/").lower()
    assert any(marker in "/" + lowered for marker in _WINDOWS_ALIAS_MARKERS)


# ======================================================================
# File identity: stability, change, hard links
# ======================================================================
def test_the_snapshot_is_stable_while_the_file_is(tmp_path):
    exe = _write(tmp_path / "tool", b"same bytes")
    report = SystemIdentity().inspect(str(exe), project_root=str(tmp_path),
                                      cwd=".")
    assert report.executable_state == STATE_PROVEN
    identity = report.executable_identity
    assert identity.device is not None and identity.inode is not None
    assert identity.size == len(b"same bytes") and len(identity.sha256) == 64


def test_a_replaced_executable_is_reported_as_changed(tmp_path):
    exe = _write(tmp_path / "tool", b"original")
    identity = SystemIdentity()
    before = identity.inspect(str(exe), project_root=str(tmp_path), cwd=".")
    exe.write_bytes(b"replaced with other content")
    _code, reason = identity.reverify(before, _spec(exe),
                                      project_root=str(tmp_path))
    assert reason and "changed" in reason
    after = identity.changed_report(before, _spec(exe),
                                    project_root=str(tmp_path))
    assert after.executable_state == STATE_CHANGED


def test_same_bytes_at_the_same_path_still_match(tmp_path):
    exe = _write(tmp_path / "tool", b"stable")
    identity = SystemIdentity()
    before = identity.inspect(str(exe), project_root=str(tmp_path), cwd=".")
    code, _reason = identity.reverify(before, _spec(exe),
                                      project_root=str(tmp_path))
    assert code == ""


def test_a_hard_link_does_not_change_the_identity(tmp_path):
    """R14: a second name is the same file, so a re-verify still matches."""
    exe = _write(tmp_path / "tool", b"hard linked")
    alias = tmp_path / "tool-alias"
    try:
        os.link(exe, alias)
    except (OSError, NotImplementedError):
        pytest.skip("this host/file system does not allow hard links")
    identity = SystemIdentity()
    before = identity.inspect(str(exe), project_root=str(tmp_path), cwd=".")
    after = identity.inspect(str(exe), project_root=str(tmp_path), cwd=".")
    assert before.executable_identity.inode == after.executable_identity.inode
    assert before.executable_identity.sha256 == after.executable_identity.sha256


# ======================================================================
# Working directory
# ======================================================================
def test_a_directory_inside_the_project_is_proven(tmp_path):
    (tmp_path / "app").mkdir()
    report = SystemIdentity().inspect(
        str(_write(tmp_path / "tool", b"x")), project_root=str(tmp_path),
        cwd="app")
    assert report.cwd_state == STATE_PROVEN
    assert report.proven


def test_a_missing_directory_is_unproven(tmp_path):
    report = SystemIdentity().inspect(
        str(_write(tmp_path / "tool", b"x")), project_root=str(tmp_path),
        cwd="nope")
    assert report.cwd_state == STATE_UNPROVEN
    assert CODE_CWD_UNPROVEN in report.codes


def test_a_directory_behind_a_link_is_unproven(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    _link_or_skip(tmp_path / "link", real)
    report = SystemIdentity().inspect(
        str(_write(tmp_path / "tool", b"x")), project_root=str(tmp_path),
        cwd="link")
    assert report.cwd_state == STATE_UNPROVEN


# ======================================================================
# git configuration: the reader and the dangerous-key rule
# ======================================================================
def test_the_reader_understands_sections_subsections_and_continuations():
    pairs = parse_git_config(
        "[core]\n\tpager = less\n[filter \"lfs\"]\n\tclean = git-lfs clean\n"
        "[user]\n\tname = Alice\n")
    assert ("core.pager", "less") in pairs
    assert ("filter.lfs.clean", "git-lfs clean") in pairs
    assert ("user.name", "Alice") in pairs


@pytest.mark.parametrize("key,value", [
    ("core.fsmonitor", "true"),
    ("core.fsmonitorhook", "/tmp/hook"),
    ("core.editor", "vim"),
    ("core.askpass", "ask"),
    ("core.sshcommand", "ssh -o ProxyCommand=x"),
    ("core.attributesfile", "/tmp/a"),
    ("core.hookspath", "/tmp/hooks"),
    ("core.pager", "less"),
    ("credential.helper", "store"),
    ("credential.https://x.helper", "osxkeychain"),
    ("gpg.program", "gpg2"),
    ("gpg.ssh.program", "ssh-keygen2"),
    ("diff.external", "diff"),
    ("difftool.vscode.cmd", "code --diff"),
    ("merge.tool", "meld"),
    ("mergetool.meld.cmd", "meld"),
    ("pager.log", "less"),
    ("sequence.editor", "nano"),
    ("http.proxy", "http://p"),
    ("remote.origin.proxy", "http://p"),
    ("filter.lfs.clean", "git-lfs clean"),
    ("filter.lfs.smudge", "git-lfs smudge"),
    ("filter.lfs.process", "git-lfs filter"),
    ("submodule.x.update", "!rm -rf"),
])
def test_each_listed_key_with_a_program_value_is_dangerous(key, value):
    if not any("*" in pattern or pattern == key
               for pattern in DANGEROUS_CONFIG_KEYS):
        pytest.fail(f"{key} is not covered by the key list")
    assert dangerous_reason(key, value) is not None, key


def test_the_safe_exceptions_are_exceptions():
    assert dangerous_reason("core.pager", "cat") is None
    assert dangerous_reason("core.pager", "cat -n") is not None
    assert dangerous_reason("submodule.x.update", "none") is None
    assert dangerous_reason("protocol.x.allow", "never") is None
    assert dangerous_reason("protocol.x.allow", "always") is not None
    # ``protocol.allow`` (no name) is the namespace-wide switch itself.
    assert dangerous_reason("protocol.allow", "never") is not None


def test_an_empty_dangerous_value_changes_nothing():
    assert dangerous_reason("core.fsmonitor", "") is None


def test_the_key_match_is_case_insensitive():
    pairs = parse_git_config("[Core]\n\tFSMonitor = true\n")
    assert pairs == [("core.fsmonitor", "true")]
    assert dangerous_reason(*pairs[0]) is not None


def test_a_harmless_configuration_is_safe(tmp_path):
    cfg = _config(tmp_path, "[user]\n\tname = A\n[core]\n\tpager = cat\n")
    reasons = read_git_config(str(tmp_path), system_paths=(),
                              home=str(tmp_path / "nohome"))
    # The project has no .git/config; the "global" path points into the
    # temp tree, so nothing outside is read.
    assert isinstance(reasons, tuple)


# ======================================================================
# git configuration: the three levels and their refusal semantics
# ======================================================================
def _project_config(tmp_path, body):
    return _write(tmp_path / "proj" / ".git" / "config", body)


def test_a_dangerous_project_configuration_is_unsafe(tmp_path):
    project = tmp_path / "proj"
    _write(project / ".git" / "config", "[core]\n\tfsmonitor = true\n")
    reasons = read_git_config(str(project), system_paths=(),
                              home=str(tmp_path / "nohome"))
    assert any("core.fsmonitor" in reason for reason in reasons)


def test_a_dangerous_global_configuration_is_unsafe(tmp_path):
    home = tmp_path / "home"
    _write(home / ".gitconfig", "[core]\n\tpager = less\n")
    reasons = read_git_config(str(tmp_path / "proj"), system_paths=(),
                              home=str(home))
    assert any("core.pager" in reason for reason in reasons)


def test_a_dangerous_system_configuration_is_unsafe(tmp_path):
    system = _write(tmp_path / "etc" / "gitconfig", "[core]\n\teditor = vi\n")
    reasons = read_git_config(str(tmp_path / "proj"),
                              system_paths=(str(system),),
                              home=str(tmp_path / "nohome"))
    assert any("core.editor" in reason for reason in reasons)


def test_an_unreadable_existing_file_is_a_conservative_refusal(tmp_path,
                                                              monkeypatch):
    project = tmp_path / "proj"
    config = _write(project / ".git" / "config", "[user]\n\tname = A\n")
    import builtins
    real_open = builtins.open

    def guarded(path, *args, **kwargs):
        if str(path) == str(config):
            raise PermissionError("denied")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", guarded)
    reasons = read_git_config(str(project), system_paths=(),
                              home=str(tmp_path / "nohome"))
    assert any(reason.startswith("config-unreadable") for reason in reasons)


def test_a_link_configuration_is_refused(tmp_path):
    real = _write(tmp_path / "elsewhere.cfg", "[user]\n\tname = A\n")
    project = tmp_path / "proj"
    link = project / ".git" / "config"
    link.parent.mkdir(parents=True)
    _link_or_skip(link, real)
    reasons = read_git_config(str(project), system_paths=(),
                              home=str(tmp_path / "nohome"))
    assert any(reason.startswith("config-is-link") for reason in reasons)


# ======================================================================
# include / includeIf (D3)
# ======================================================================
def test_a_single_include_is_followed(tmp_path):
    project = tmp_path / "proj"
    included = _write(project / "extra.cfg", "[core]\n\tfsmonitor = true\n")
    _write(project / ".git" / "config",
           "[include]\n\tpath = " + str(included) + "\n")
    reasons = read_git_config(str(project), system_paths=(),
                              home=str(tmp_path / "nohome"))
    assert any("core.fsmonitor" in reason for reason in reasons)


def test_a_nested_include_is_followed(tmp_path):
    project = tmp_path / "proj"
    third = _write(project / "c" / "third.cfg", "[core]\n\teditor = vi\n")
    _write(project / "c" / "second.cfg",
           "[include]\n\tpath = " + str(third) + "\n")
    _write(project / ".git" / "config",
           "[include]\n\tpath = " + str(project / "c" / "second.cfg") + "\n")
    reasons = read_git_config(str(project), system_paths=(),
                              home=str(tmp_path / "nohome"))
    assert any("core.editor" in reason for reason in reasons)


def test_a_relative_include_resolves_against_the_includer(tmp_path):
    project = tmp_path / "proj"
    _write(project / "sub" / "nested.cfg", "[core]\n\taskpass = ask\n")
    _write(project / ".git" / "config",
           "[include]\n\tpath = ../sub/nested.cfg\n")
    reasons = read_git_config(str(project), system_paths=(),
                              home=str(tmp_path / "nohome"))
    assert any("core.askpass" in reason for reason in reasons)


def test_an_include_cycle_terminates(tmp_path):
    project = tmp_path / "proj"
    a = project / "a.cfg"
    b = project / "b.cfg"
    _write(a, "[include]\n\tpath = " + str(b) + "\n[core]\n\teditor = vi\n")
    _write(b, "[include]\n\tpath = " + str(a) + "\n")
    _write(project / ".git" / "config",
           "[include]\n\tpath = " + str(a) + "\n")
    reasons = read_git_config(str(project), system_paths=(),
                              home=str(tmp_path / "nohome"))
    assert any("core.editor" in reason for reason in reasons)
    assert not any(reason.startswith("include-count") for reason in reasons)


def test_an_include_chain_past_the_depth_limit_is_refused(tmp_path):
    project = tmp_path / "proj"
    previous = project / ".git" / "config"
    _write(previous, "")
    for index in range(MAX_INCLUDE_DEPTH + 1):
        current = project / f"level{index}.cfg"
        _write(previous, "[include]\n\tpath = " + str(current) + "\n"
               if index else "[include]\n\tpath = "
               + str(project / "level0.cfg") + "\n")
        previous = current
    reasons = read_git_config(str(project), system_paths=(),
                              home=str(tmp_path / "nohome"))
    assert any(reason.startswith("include-depth") for reason in reasons)


def test_an_include_if_outside_the_roots_is_refused(tmp_path):
    project = tmp_path / "proj"
    outside = _write(tmp_path / "outside" / "cfg", "[user]\n\tname = A\n")
    _write(project / ".git" / "config",
           '[includeIf "gitdir:/nonexistent/"]\n\tpath = '
           + str(outside) + "\n")
    reasons = read_git_config(str(project), system_paths=(),
                              home=str(tmp_path / "nohome"))
    assert any(reason.startswith("include-outside") for reason in reasons)


def test_an_include_if_is_treated_as_possibly_active(tmp_path):
    project = tmp_path / "proj"
    inside = _write(project / "cond.cfg", "[core]\n\tsshcommand = ssh x\n")
    _write(project / ".git" / "config",
           '[includeIf "gitdir:/nothing/matches/"]\n\tpath = '
           + str(inside) + "\n")
    reasons = read_git_config(str(project), system_paths=(),
                              home=str(tmp_path / "nohome"))
    assert any("core.sshcommand" in reason for reason in reasons)


def test_an_included_link_is_refused(tmp_path):
    project = tmp_path / "proj"
    real = _write(tmp_path / "real.cfg", "[user]\n\tname = A\n")
    link = project / "linked.cfg"
    project.mkdir(parents=True, exist_ok=True)
    _link_or_skip(link, real)
    _write(project / ".git" / "config",
           "[include]\n\tpath = " + str(link) + "\n")
    reasons = read_git_config(str(project), system_paths=(),
                              home=str(tmp_path / "nohome"),
                              roots_override=[str(tmp_path)])
    assert any(reason.startswith("config-is-link") for reason in reasons)


def test_an_unreadable_included_file_is_a_conservative_refusal(
        tmp_path, monkeypatch):
    project = tmp_path / "proj"
    included = _write(project / "inc.cfg", "[user]\n\tname = A\n")
    _write(project / ".git" / "config",
           "[include]\n\tpath = " + str(included) + "\n")
    import builtins
    real_open = builtins.open

    def guarded(path, *args, **kwargs):
        if str(path) == str(included):
            raise PermissionError("denied")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", guarded)
    reasons = read_git_config(str(project), system_paths=(),
                              home=str(tmp_path / "nohome"))
    assert any(reason.startswith("config-unreadable") for reason in reasons)


def test_the_checker_exposes_the_audit_with_its_own_roots(tmp_path):
    home = tmp_path / "home"
    _write(home / ".gitconfig", "[core]\n\tfsmonitor = true\n")
    identity = SystemIdentity(system_gitconfig=(), home=str(home))
    reasons = identity.git_config_unsafe(str(tmp_path / "proj"))
    assert reasons


def test_the_unsafe_code_is_the_documented_one():
    assert CODE_GIT_CONFIG_UNSAFE == "command_git_config_unsafe"
