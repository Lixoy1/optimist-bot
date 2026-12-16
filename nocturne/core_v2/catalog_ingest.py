"""Import the repository's existing Dampir JSON files as archive-only records."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .db import transaction
from .fact_store import (
    add_alias, add_entity_snapshot, add_evidence_snapshot, add_relation,
    register_entity, register_source, upsert_fact,
)
from .normalization import canonical_json, now_iso, sha256_text

SOURCE_ID = "src_dampir_repository_5_1_0"


def _read_json(data_dir: Path, name: str) -> Any:
    path = data_dir / name
    if not path.is_file():
        raise FileNotFoundError(f"Required NOCTURNE catalogue file is missing: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _entity(
    conn, *, entity_id: str, entity_type: str, game_id: Any, name: str,
    display_name: str | None, record: dict[str, Any], dataset_version: str,
    source_id: str, evidence_id: str, captured_at: str, language: str | None = None,
    aliases: list[tuple[str, str, str]] | None = None,
) -> None:
    register_entity(
        conn, entity_id, entity_type, name, game_id=game_id,
        display_name=display_name or name, language=language,
        metadata={"dataset_version":dataset_version},
    )
    add_entity_snapshot(
        conn, entity_id=entity_id, dataset_version=dataset_version,
        source_id=source_id, record=record, captured_at=captured_at,
        record_status="archive_record",
    )
    for alias, lang, kind in aliases or []:
        add_alias(
            conn, entity_id, alias, language=lang, alias_type=kind,
            resolution_status="confirmed", source_id=source_id,
            evidence_id=evidence_id,
        )
    for key, value in sorted(record.items()):
        upsert_fact(conn, {
            "fact_id":f"fact_{entity_id}_{key}",
            "subject_id":entity_id,"predicate":key,"value":value,
            "primary_source_id":source_id,"status":"archive_record",
            "notes":"Dampir repository catalogue snapshot. Archive data only; not confirmation of current live-game mechanics.",
            "evidence":[{"evidence_id":evidence_id,"stance":"supports","note":f"catalogue field: {key}"}],
        })


def import_local_catalog(conn, data_dir: str | Path) -> dict[str, Any]:
    """Idempotently ingest existing NOCTURNE catalogue JSON without editing legacy data."""
    root = Path(data_dir).expanduser().resolve()
    manifest = _read_json(root, "catalogue_manifest.json")
    wardens = _read_json(root, "wardens.json")
    lovers = _read_json(root, "lovers.json")
    items = _read_json(root, "items.json")
    conclave = _read_json(root, "conclave_levels.json")
    courtyard = _read_json(root, "courtyard_levels.json")
    presence_curve = _read_json(root, "lover_presence_levels.json")
    promotions = _read_json(root, "warden_promotes.json")
    names_ru = _read_json(root, "names_ru.json")
    names_en = _read_json(root, "names_en.json")

    source_meta = manifest.get("data_source", {})
    dataset_version = "5.1.0"
    captured_at = source_meta.get("imported_on") or now_iso()
    records = {
        "wardens":len(wardens),"lovers":len(lovers),"items":len(items),
        "conclave_levels":len(conclave),"courtyard_levels":len(courtyard),
        "lover_presence_levels":len(presence_curve),"warden_promotes":len(promotions),
    }
    source_payload = {
        "source_id":SOURCE_ID,"source_type":"community_reference_snapshot",
        "title":"Помощник Дампира — каталог v5.1.0",
        "url":source_meta.get("repository"),
        "publisher":"Lixoy1 / Vampire-Dominion-Calculator",
        "language":"ru/en","url_status":"verified_opened","access_status":"public",
        "retrieved_at":captured_at,
        "notes":"Pinned static community archive. The repository manifest explicitly says this is not a live game API.",
        "metadata":{"pinned_ref":source_meta.get("ref"),"imported_on":captured_at,
                    "official_source":False,"dataset_version":dataset_version,
                    "record_counts":records},
    }
    digest = sha256_text(canonical_json({
        "manifest":manifest,"records":records,
        "files":{name:sha256_text((root/name).read_text(encoding="utf-8")) for name in (
            "wardens.json","lovers.json","items.json","conclave_levels.json",
            "courtyard_levels.json","lover_presence_levels.json","warden_promotes.json",
            "names_ru.json","names_en.json"
        )},
    }))
    evidence_id = f"ev_dampir_catalogue_{digest[:20]}"
    stats = {
        "entities":0,"entity_snapshots":0,"fact_versions":0,"relations":0,
        "aliases":0,"assets":0,
    }
    ru_wardens = names_ru.get("warden",{})
    en_wardens = names_en.get("warden",{})
    ru_lovers = names_ru.get("lover",{})
    en_lovers = names_en.get("lover",{})
    ru_items = names_ru.get("item",{})
    en_items = names_en.get("item",{})

    with transaction(conn):
        register_source(conn, source_payload)
        add_evidence_snapshot(conn,{
            "evidence_id":evidence_id,"source_id":SOURCE_ID,
            "source_url":source_meta.get("repository"),
            "page_title":"Vampire Dominion catalogue manifest / Dampir v5.1.0",
            "content_hash":digest,"captured_at":captured_at,
            "language":"ru/en","evidence_kind":"catalogue_snapshot",
            "excerpt":"Static catalogue snapshot imported into NOCTURNE. Not a live API and not official game rules.",
            "locator":{"manifest":"catalogue_manifest.json","pinned_ref":source_meta.get("ref")},
            "review_status":"reviewed",
            "notes":json.dumps(records,ensure_ascii=False),
        })

        entity_ids: dict[tuple[str,str],str] = {}
        def add_simple(kind: str, record: dict[str,Any], *, game_id: Any,
                       name: str, display: str | None, aliases=None) -> str:
            entity_id=f"{kind}_{game_id}"
            before=conn.execute("SELECT COUNT(*) FROM entities WHERE entity_id=?",(entity_id,)).fetchone()[0]
            _entity(conn,entity_id=entity_id,entity_type=kind,game_id=game_id,
                    name=name,display_name=display,record=record,dataset_version=dataset_version,
                    source_id=SOURCE_ID,evidence_id=evidence_id,captured_at=captured_at,language="en",aliases=aliases)
            if not before:
                stats["entities"]+=1
                stats["entity_snapshots"]+=1
            stats["fact_versions"]+=len(record)
            return entity_id

        # Wardens and their nested talent/aura/skin templates.
        for w in wardens:
            en=str(w.get("name") or f"WARDEN_{w['id']}")
            ru=ru_wardens.get(en)
            ru_aliases=[]
            if ru:
                ru_aliases.append((ru,"ru","localized"))
                ru_aliases.extend((part.strip(),"ru","gender_variant") for part in ru.split("/") if part.strip() and part.strip()!=ru)
            wid=add_simple("warden",w,game_id=w["id"],name=en,display=ru,aliases=[(en,"en","localized"),*ru_aliases])
            entity_ids[("warden",str(w["id"]))]=wid
            if ru: stats["aliases"]+=1+max(0,len(ru.split("/"))-1)
            stats["aliases"]+=1
            for collection, entity_type in (("talents","talent"),("auras","aura")):
                for index,record in enumerate(w.get(collection,[]) or []):
                    item=dict(record)
                    raw_id=item.get("id",index)
                    eid=f"{entity_type}_{w['id']}_{raw_id}"
                    label=str(item.get("name") or f"{entity_type}_{raw_id}")
                    add_simple(entity_type,item,game_id=f"{w['id']}_{raw_id}",name=label,
                               display=label)
                    owner_entity=eid
                    add_relation(conn,relation_id=f"rel_warden_{w['id']}_{entity_type}_{raw_id}",
                                 from_entity_id=wid,to_entity_id=eid,
                                 relation_type=f"has_{entity_type}",status="archive_record",
                                 source_id=SOURCE_ID,evidence_note=f"Nested {collection} record in Warden catalogue.")
                    stats["relations"]+=1
            for skin in w.get("skins",[]) or []:
                item=dict(skin)
                sid=item.get("id","unknown")
                eid=f"skin_warden_{w['id']}_{sid}"
                add_simple("skin",item,game_id=f"warden_{w['id']}_{sid}",
                           name=str(item.get("name") or eid),display=str(item.get("name") or eid))
                add_relation(conn,relation_id=f"rel_warden_{w['id']}_skin_{sid}",
                             from_entity_id=wid,to_entity_id=eid,relation_type="has_skin",
                             status="archive_record",source_id=SOURCE_ID,
                             evidence_note="Nested skin record in Warden catalogue.")
                stats["relations"]+=1

        # Lovers, Scarlet Bonds, Presences and skins.
        for lover in lovers:
            en=str(lover.get("name") or f"LOVER_{lover['id']}")
            ru=ru_lovers.get(en)
            ru_aliases=[]
            if ru:
                ru_aliases.append((ru,"ru","localized"))
                ru_aliases.extend((part.strip(),"ru","gender_variant") for part in ru.split("/") if part.strip() and part.strip()!=ru)
            lid=add_simple("lover",lover,game_id=lover["id"],name=en,display=ru,
                           aliases=[(en,"en","localized"),*ru_aliases])
            entity_ids[("lover",str(lover["id"]))]=lid
            stats["aliases"]+=1+(1+max(0,len(ru.split("/"))-1) if ru else 0)
            for collection,entity_type in (("scarlet_bonds","scarlet_bond"),("presences","presence"),("skins","skin")):
                for index,record in enumerate(lover.get(collection,[]) or []):
                    item=dict(record)
                    rid=item.get("id",index)
                    eid=f"{entity_type}_lover_{lover['id']}_{rid}"
                    label=str(item.get("name") or f"{entity_type}_{rid}")
                    add_simple(entity_type,item,game_id=f"lover_{lover['id']}_{rid}",name=label,display=label)
                    add_relation(conn,relation_id=f"rel_lover_{lover['id']}_{entity_type}_{rid}",
                                 from_entity_id=lid,to_entity_id=eid,
                                 relation_type=f"has_{entity_type}",status="archive_record",
                                 source_id=SOURCE_ID,evidence_note=f"Nested {collection} record in Lover catalogue.")
                    stats["relations"]+=1

        # Items.
        for item in items:
            key=str(item.get("name") or f"ITEM_{item['id']}")
            ru=ru_items.get(key)
            en_name=en_items.get(key)
            aliases=[(key,"en","localized")]
            if ru: aliases.append((ru,"ru","localized"))
            iid=add_simple("item",item,game_id=item["id"],name=key,display=ru or en_name or key,aliases=aliases)
            entity_ids[("item",str(item["id"]))]=iid
            stats["aliases"]+=len(aliases)

        # Stable cross-links: Warden ↔ Lover pairings and talent material requirements.
        for w in wardens:
            warden_id = entity_ids.get(("warden", str(w["id"])))
            lover_id = entity_ids.get(("lover", str(w.get("lover_id"))))
            if warden_id and lover_id:
                add_relation(
                    conn, relation_id=f"rel_warden_{w['id']}_paired_with_lover_{w['lover_id']}",
                    from_entity_id=warden_id, to_entity_id=lover_id,
                    relation_type="paired_with", status="archive_record",
                    source_id=SOURCE_ID,
                    evidence_note="Explicit lover_id pairing in the static Warden catalogue.",
                )
                stats["relations"] += 1
            for talent in w.get("talents", []) or []:
                talent_entity = f"talent_{w['id']}_{talent.get('id')}"
                if not conn.execute("SELECT 1 FROM entities WHERE entity_id=?", (talent_entity,)).fetchone():
                    continue
                for field in ("script_item_id", "scroll_item_id"):
                    item_entity = entity_ids.get(("item", str(talent.get(field))))
                    if item_entity:
                        add_relation(
                            conn,
                            relation_id=f"rel_talent_{w['id']}_{talent.get('id')}_{field}_{talent.get(field)}",
                            from_entity_id=talent_entity, to_entity_id=item_entity,
                            relation_type="uses_item", status="archive_record",
                            source_id=SOURCE_ID,
                            evidence_note=f"Explicit {field} in the archived talent record.",
                        )
                        stats["relations"] += 1

        # Promotions and progression tables are first-class entities.
        system_records = [
            ("conclave","game_system_conclave","Конклав",conclave,"conclave_level"),
            ("courtyard","game_system_courtyard","Сад",courtyard,"courtyard_level"),
            ("presence_curve","game_system_presence_curve","Кривая Веяний",presence_curve,"presence_curve_row"),
            ("warden_promotes","game_system_warden_promotions","Прорывы Смотрителей",promotions,"warden_promotion"),
        ]
        for sysname,system_id,display,rows,child_type in system_records:
            _entity(conn,entity_id=system_id,entity_type="game_system",game_id=None,
                    name=sysname,display_name=display,
                    record={"system":sysname,"row_count":len(rows),"dataset_version":dataset_version},
                    dataset_version=dataset_version,source_id=SOURCE_ID,evidence_id=evidence_id,captured_at=captured_at,
                    language="ru",aliases=[(display,"ru","localized"),(sysname,"en","localized")])
            for index,record in enumerate(rows):
                rid=record.get("id",index)
                eid=f"{child_type}_{rid}"
                add_simple(child_type,dict(record),game_id=rid,
                           name=f"{display} · {rid}",display=f"{display} · {rid}")
                add_relation(conn,relation_id=f"rel_{system_id}_{eid}",
                             from_entity_id=system_id,to_entity_id=eid,
                             relation_type="has_progression_level",status="archive_record",
                             source_id=SOURCE_ID,evidence_note=f"Row {rid} in {sysname} archive table.")
                stats["relations"]+=1

        # Images stay in the original lazy asset pipeline. Only manifest references are recorded.
        for kind,records_list in (("warden",wardens),("lover",lovers),("item",items)):
            for rec in records_list:
                paths=[v for k,v in rec.items() if k.startswith("icon_path") and isinstance(v,str) and v]
                for path in paths:
                    asset_id=f"asset_{kind}_{rec['id']}_{path}"
                    owner_id=entity_ids.get((kind,str(rec["id"])))
                    conn.execute(
                        """INSERT INTO assets(asset_id,asset_type,owner_entity_id,game_record_id,
                           relative_path,repository_url,path_exists_in_repository_tree,source_id,
                           visual_review_status,notes) VALUES(?,?,?,?,?,?,?,?,?,?)
                           ON CONFLICT(asset_id) DO NOTHING""",
                        (asset_id,f"{kind}_icon",owner_id,str(rec["id"]),path,
                         f"{source_meta.get('repository','').rstrip('/')}/blob/{source_meta.get('ref','')}/{path}",
                         1,SOURCE_ID,"not_visually_reviewed",
                         "Referenced by existing catalogue. Lazy image loading remains unchanged; pixels were not visually reviewed."),
                    )
                    stats["assets"]+=1
                # Preserve skin image ownership too; all 105 skin refs remain lazy-loaded by legacy code.
                for skin in rec.get("skins",[]) or []:
                    skin_id=skin.get("id")
                    skin_path=skin.get("icon_path")
                    if not skin_id or not skin_path:
                        continue
                    skin_entity=f"skin_{kind}_{rec['id']}_{skin_id}"
                    conn.execute(
                        """INSERT INTO assets(asset_id,asset_type,owner_entity_id,game_record_id,
                           relative_path,repository_url,path_exists_in_repository_tree,source_id,
                           visual_review_status,notes) VALUES(?,?,?,?,?,?,?,?,?,?)
                           ON CONFLICT(asset_id) DO NOTHING""",
                        (f"asset_skin_{kind}_{rec['id']}_{skin_id}","skin_icon",skin_entity,
                         str(skin_id),skin_path,
                         f"{source_meta.get('repository','').rstrip('/')}/blob/{source_meta.get('ref','')}/{skin_path}",
                         1,SOURCE_ID,"not_visually_reviewed",
                         "Referenced by the existing skin catalogue. Image pixels were not visually reviewed."),
                    )
                    stats["assets"]+=1
    conflict_rows = [
        ("conflict_warden_roster_woden_wotan","warden_10530","entity_identity",
         "WODEN/WOTAN: the game catalogue uses WODEN; community materials also use WOTAN. Do not merge aliases without direct evidence."),
        ("conflict_talent_level_cap", "game_system_warden_progression", "mechanic_limit",
         "Community reports disagree on the talent level cap (300 vs 320). Current live-game value is not confirmed."),
        ("conflict_alastair_talent_stars","warden_10170","catalogue_mismatch",
         "Community materials report different Alastair Spirit talent star totals. Preserve source-specific snapshots; no current value confirmed."),
        ("conflict_strength_bats_cost", None, "mechanic_effect",
         "The claim that Strength reduces Bats costs is not established by primary evidence; exclude it from deterministic calculators."),
        ("conflict_aura_bonus_stacking", None, "modifier_stacking",
         "Separate +12% and +20% aura bonus reports must not be added or multiplied until stacking is directly tested."),
        ("conflict_underworld_raid_50_percent", None, "mode_mechanic",
         "The claimed 50% Underworld raid amount remains a community assertion pending direct in-game evidence."),
        ("conflict_conclave_workbook_vs_catalogue","game_system_conclave","source_disagreement",
         "The legacy workbook v1.4 and Dampir v5.1.0 differ across Conclave thresholds/costs. Keep both source versions; neither alone proves live server truth."),
    ]
    stamp = now_iso()
    for conflict_id, subject_id, conflict_type, summary in conflict_rows:
        if subject_id and not conn.execute("SELECT 1 FROM entities WHERE entity_id=?", (subject_id,)).fetchone():
            subject_id = None
        conn.execute(
            """INSERT INTO conflicts(conflict_id,subject_id,conflict_type,state,summary,created_at,updated_at)
               VALUES(?,?,?,'open',?,?,?)
               ON CONFLICT(conflict_id) DO UPDATE SET
                 summary=excluded.summary, updated_at=excluded.updated_at""",
            (conflict_id,subject_id,conflict_type,summary,stamp,stamp),
        )
    conn.execute(
        """INSERT INTO knowledge_gaps(gap_id,topic,question,impact,priority,status,
           verification_method,acceptance_criteria,created_at,updated_at)
           VALUES(?,?,?,?,?,'open',?,?,?,?)
           ON CONFLICT(gap_id) DO UPDATE SET
             question=excluded.question, updated_at=excluded.updated_at""",
        ("gap_legacy_item_count_240_vs_237","Catalogue completeness",
         "An earlier archive reference mentioned 240 items while the current Dampir v5.1.0 catalogue contains 237. Identify the three-record difference by item ID.",
         "Do not fabricate or silently merge missing item records.",
         3,"Compare the historical data export and v5.1.0 item IDs.",
         "A reproducible item-ID diff explains the mismatch or the gap remains open.",
         stamp,stamp),
    )
    return {
        "dataset_version":dataset_version,"source_id":SOURCE_ID,
        "counts":stats,"catalogue_counts":records,
        "status":"archive_record_only_not_live_game_confirmation",
    }
