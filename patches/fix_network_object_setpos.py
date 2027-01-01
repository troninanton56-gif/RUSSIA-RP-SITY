from pathlib import Path
import sys

root = Path(sys.argv[1]).resolve()
source = root / "app/src/main/cpp/multirium/game/net/ObjectMP.cpp"
text = source.read_text(encoding="utf-8")

old = """void CObject::SetPos(float x, float y, float z)
{
    if (GamePool_Object_GetAt(m_dwGTAId))
    {
        ScriptCommand(&put_object_at, m_dwGTAId, x, y, z);
    }
}"""
new = """void CObject::SetPos(float x, float y, float z)
{
    // Do not route a network-object position update through GTA SCM opcode
    // 0x00C1 (put_object_at). Resolve the pool entity and update it directly.
    // The SCM path can dereference a stale entity during object streaming.
    CEntity* entity = GamePool_Object_GetAt(m_dwGTAId);
    if (!entity)
    {
        m_pEntity = nullptr;
        return;
    }

    // GTA object-pool entries are CObject instances (CPhysical-derived).
    m_pEntity = static_cast<CPhysical*>(entity);
    entity->SetPosn(x, y, z);
}"""
if text.count(old) != 1:
    raise SystemExit("Expected original CObject::SetPos implementation exactly once; refusing unsafe patch")
text = text.replace(old, new, 1)
source.write_text(text, encoding="utf-8", newline="\n")
print("Patched CObject::SetPos: removed SCM put_object_at call")
