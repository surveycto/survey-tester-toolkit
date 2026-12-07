"""Capability declarations. Browser setup needs no saved server account or connection file."""
import paths

def capabilities_of(config):
    caps=(config or {}).get('capabilities',{})
    return {'browser':caps.get('browser',True)}

def resolve(*args,**kwargs):
    raise ValueError(paths.not_included_reason('direct_server'))
