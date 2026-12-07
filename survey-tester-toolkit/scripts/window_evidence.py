"""Count supplied historical evidence records locally. Own project summary code, no access lifecycle or server operations."""

def windows_summary(session_logs, *, authorized=None, launch_summaries=None):
    """Access-window and temporary-setting counts from one or more ``run_session`` logs (v0.4.3).

    Keeps apart: windows authorized, launches requested, access actually enabled, access
    restored and verified, windows that failed before access was enabled, and each temporary
    settings change with its verified restoration. ``launch_summaries`` ({case: launcher
    summary}) fills ``access_enable_attempted`` for logs written before v0.4.3.
    """
    launch_summaries = launch_summaries or {}
    windows, cycles = [], []
    for n, log in enumerate(session_logs, 1):
        for w in log.get('windows', []):
            w = dict(w)
            ls = launch_summaries.get(w['case']) or {}
            if w.get('access_enable_attempted') is None and 'enable_attempted' in ls:
                w['access_enable_attempted'] = ls['enable_attempted']
                w['access_enabled'] = ls.get('enable_verified')
            w['settings_session'] = n
            windows.append(w)
        changed = [s for s in log.get('stages', []) if s['stage'] == 'setting_changed']
        restored = [s for s in log.get('stages', []) if s['stage'] == 'settings_restored']
        for c in changed:
            r = restored[-1] if restored else None
            cycles.append({'settings_session': n, 'setting': c['setting'], 'temporary_value': c['value'],
                           'changed_at': c['time'], 'restored_to': (r or {}).get('restored_to', {}).get(c['setting']),
                           'restored_at': (r or {}).get('time'), 'restoration_verified': bool(r and r.get('verified'))})
    enabled = [w for w in windows if w.get('access_enable_attempted') is not False]
    counts = {
        'windows_authorized': authorized,
        'window_launches_requested': len(windows),
        'access_enabled': sum(1 for w in windows if w.get('access_enabled')),
        'access_restored_verified': sum(1 for w in enabled if w.get('restore_verified')),
        'failed_before_access_enabled': sum(1 for w in windows if w.get('access_enable_attempted') is False),
        'access_enable_unknown': sum(1 for w in windows if w.get('access_enable_attempted') is None),
        'settings_sessions': len(session_logs),
        'temporary_setting_changes': len(cycles),
        'temporary_setting_changes_restored_verified': sum(1 for c in cycles if c['restoration_verified']),
    }
    return {'counts': counts, 'windows': windows, 'setting_cycles': cycles}
