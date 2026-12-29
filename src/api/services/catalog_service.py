"""
Catalog service — queries institutes, courses, and batches from the database
and formats batch facts as a CSV for the analysis pipeline.
"""

import csv
import io
import logging
import re
from typing import Any, Optional
from sqlalchemy import text
from src.api.db import new_session

logger = logging.getLogger(__name__)


def get_course_catalog() -> dict[str, Any]:
    """
    Fetch the hierarchical catalog:
    {
        "<institute_name>": {
            "id": "<institute_id>",
            "courses": {
                "<course_name>": {
                    "id": "<course_id>",
                    "batches": {
                        "<batch_number>": "<batch_id>",
                        ...
                    }
                },
                ...
            }
        },
        ...
    }
    """
    db = new_session()
    try:
        query = text("""
            SELECT 
                i.id as institute_id,
                i.name as institute_name,
                c.id as course_id,
                c.name as course_name,
                b.id as batch_id,
                b.batch_number
            FROM institutes i
            JOIN courses c ON c.institute_id = i.id
            JOIN batches b ON b.course_id = c.id
            ORDER BY i.name ASC, c.name ASC, b.batch_number ASC
        """)
        rows = db.execute(query).fetchall()

        catalog: dict[str, Any] = {}
        for r in rows:
            inst_id = str(r[0])
            inst_name = str(r[1]).strip()
            course_id = str(r[2])
            course_name = str(r[3]).strip()
            batch_id = str(r[4])
            batch_num = str(r[5]).strip()

            if inst_name not in catalog:
                catalog[inst_name] = {"id": inst_id, "courses": {}}
            if course_name not in catalog[inst_name]["courses"]:
                catalog[inst_name]["courses"][course_name] = {"id": course_id, "batches": {}}
            catalog[inst_name]["courses"][course_name]["batches"][batch_num] = batch_id

        return catalog
    except Exception as exc:
        logger.error(f"Failed to fetch course catalog from database: {exc}", exc_info=True)
        return {}
    finally:
        db.close()


def get_batch_data(batch_id: str) -> tuple[dict[str, Any], str, str, str]:
    """
    Fetch facts and parent metadata for a given batch.
    Returns: (facts_dict, institute_name, course_name, batch_number)
    """
    db = new_session()
    try:
        query = text("""
            SELECT 
                b.facts,
                i.name as institute_name,
                c.name as course_name,
                b.batch_number
            FROM batches b
            JOIN courses c ON c.id = b.course_id
            JOIN institutes i ON i.id = c.institute_id
            WHERE b.id = :batch_id
        """)
        row = db.execute(query, {"batch_id": batch_id}).fetchone()
        if not row:
            return {}, "", "", ""

        facts = row[0] if isinstance(row[0], dict) else {}
        inst_name = str(row[1]).strip() if row[1] else ""
        course_name = str(row[2]).strip() if row[2] else ""
        batch_num = str(row[3]).strip() if row[3] else ""

        return facts, inst_name, course_name, batch_num
    except Exception as exc:
        logger.error(f"Failed to fetch batch data for {batch_id}: {exc}", exc_info=True)
        return {}, "", "", ""
    finally:
        db.close()


def facts_to_csv(
    facts: dict[str, Any],
    institute_name: Optional[str] = None,
    course_name: Optional[str] = None,
    batch_number: Optional[str] = None,
) -> str:
    """
    Convert a batch's facts JSON dictionary into a 2-column CSV string
    matching the format expected by the LLM analysis prompt.
    """
    output = io.StringIO()
    writer = csv.writer(output, quoting=csv.QUOTE_MINIMAL)

    # Standard header line
    writer.writerow(["id", ""])

    # Ensure critical identifiers exist in the CSV even if missing from facts dict
    data = dict(facts)
    if institute_name and "Institute" not in data and "Institution" not in data:
        data["Institute"] = institute_name
    if course_name and "Program Name" not in data:
        data["Program Name"] = course_name
    if batch_number and "Batch No." not in data:
        data["Batch No."] = str(batch_number)

    for key, value in data.items():
        val_str = "" if value is None else str(value)
        writer.writerow([key, val_str])

    return output.getvalue()

