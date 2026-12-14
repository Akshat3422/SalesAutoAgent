import json
import threading
import requests
from collections import defaultdict
from django.http import JsonResponse
from django.conf import settings
from rest_framework.decorators import api_view
from django.utils import timezone
from asgiref.sync import sync_to_async
from sales.outreach.models import Outreach
from sales.contacts.models import Contact
from sales.campaigns.models import Campaign
from .email_sender import send_approved_outreach, send_email_payload
from .company_mail_agent import send_grouped_company_outreach
from . import run_queue

@api_view(["POST"])
def agent_trigger_view(request):
    """
    Start a pipeline run, or join the queue if another run is in progress.
    Each user can have one run in progress or waiting at a time.
    """
    try:
        data = json.loads(request.body)
        keyword = data.get("keyword", "EdTech India AI")
        campaign_name = data.get("campaign_name", None)
        campaign_id = data.get("campaign_id", None)
    except Exception:
        keyword = "EdTech India AI"
        campaign_name = None
        campaign_id = None

    # Resolve campaign: one of this user's, or a new one owned by them.
    # Every run has a campaign, so its results always belong to a user.
    campaign = None
    if campaign_id:
        campaign = Campaign.objects.filter(
            id=campaign_id, user=request.user, is_deleted=False
        ).first()
        if campaign is None:
            return JsonResponse({"error": "Campaign not found"}, status=404)

    if campaign is None:
        campaign, _ = Campaign.objects.get_or_create(
            user=request.user,
            name=campaign_name or keyword,
            is_deleted=False,
            defaults={
                "description": f"Auto-created for keyword: {keyword}",
                "is_active": True,
            },
        )

    try:
        run_queue.submit(request.user.id, keyword, campaign.id, campaign.name)
    except run_queue.AlreadyQueued:
        return JsonResponse(
            {"error": "You already have a campaign running or waiting in the queue."},
            status=409,
        )

    status = run_queue.status_for(request.user.id)
    queued = status["queued"] and status["queue_position"] is not None and status["pipeline_busy"]
    return JsonResponse(
        {
            "message": (
                f"Queued at position {status['queue_position']}."
                if queued
                else "Agent pipeline triggered successfully."
            ),
            "keyword": keyword,
            "campaign_id": campaign.id,
            "campaign_name": campaign.name,
            "queued": queued,
            "queue_position": status["queue_position"] if queued else None,
            "estimated_start_seconds": status["estimated_start_seconds"] if queued else 0,
            "estimated_run_seconds": status["estimated_run_seconds"],
        },
        status=202,
    )


@api_view(["GET"])
def pipeline_status_view(request):
    """
    This user's run: running, waiting (with position and estimated start), or last result.
    Other users' runs show only as pipeline_busy and in queue_length.
    """
    return JsonResponse(run_queue.status_for(request.user.id))


@api_view(["POST"])
def cancel_queued_run_view(request):
    """Leave the queue. A run that has already started can't be cancelled."""
    if run_queue.cancel(request.user.id):
        return JsonResponse({"status": "success", "message": "Removed from the queue."})
    return JsonResponse({"error": "You have no campaign waiting in the queue."}, status=404)


@api_view(["GET"])
def approval_queue_view(request):
    """
    GET: List all drafted emails waiting for approval.
    """
    if request.method == "GET":
        campaign_id = request.GET.get("campaign_id")
        drafts = Outreach.objects.filter(
            status="drafted", email_type="personalized", campaign__user=request.user
        ).select_related(
            "contact", "company"
        )
        if campaign_id:
            drafts = drafts.filter(campaign_id=campaign_id)
            
        data = []
        for d in drafts:
            data.append(
                {
                    "id": d.id,
                    "company_name": d.company.company_name,
                    "industry": d.company.industry,
                    "ai_gaps": d.company.ai_gaps_detected,
                    "contact_name": d.contact.contact_name,
                    "contact_email": d.contact.contact_email,
                    "contact_role": d.contact.contact_role,
                    "subject": d.email_subject,
                    "body": d.email_body,
                    "created_at": d.created_at.isoformat() if d.created_at else None,
                }
            )
        return JsonResponse({"status": "success", "data": data})

    return JsonResponse({"error": "Only GET allowed"}, status=405)


@api_view(["GET"])
def bulk_queue_view(request):
    """
    GET: List all BULK drafted emails grouped by campaign.
    """
    if request.method == "GET":
        campaign_id = request.GET.get("campaign_id")
        qs = Outreach.objects.filter(
            status="drafted", email_type="bulk", campaign__user=request.user
        ).select_related(
            "contact", "company"
        )
        if campaign_id:
            qs = qs.filter(campaign_id=campaign_id)
            
        data = []
        for d in qs:
            data.append(
                {
                    "id": d.id,
                    "company_id": d.company.id,
                    "company_name": d.company.company_name,
                    "company_domain": d.company.domain,
                    "contact_id": d.contact.id,
                    "contact_name": d.contact.contact_name,
                    "contact_email": d.contact.contact_email,
                    "contact_role": d.contact.contact_role,
                    "subject": d.email_subject,
                    "body": d.email_body,
                    "edited_subject": d.edited_subject,
                    "edited_body": d.edited_body,
                    "created_at": d.created_at.isoformat() if d.created_at else None,
                }
            )
        return JsonResponse({"status": "success", "data": data})

    return JsonResponse({"error": "Only GET allowed"}, status=405)


@api_view(["GET"])
def grouped_company_outreach_view(request):
    """
    GET: Return approved outreach grouped by company for frontend coordination.
    """
    if request.method != "GET":
        return JsonResponse({"error": "Only GET allowed"}, status=405)

    campaign_id = request.GET.get("campaign_id")
    qs = Outreach.objects.filter(
        status="approved", campaign__user=request.user
    ).select_related("company", "contact")
    if campaign_id:
        qs = qs.filter(campaign_id=campaign_id)
        
    approved_rows = list(qs.order_by("company_id", "created_at"))
    grouped = defaultdict(list)
    for outreach in approved_rows:
        grouped[outreach.company_id].append(outreach)

    data = []
    for company_id, rows in grouped.items():
        company = rows[0].company
        contacts = list(
            Contact.objects.filter(company_id=company_id, contact_email__isnull=False)
            .exclude(contact_email="")
            .order_by("created_at")
        )
        data.append(
            {
                "company_id": company_id,
                "company_name": company.company_name,
                "company_domain": company.domain,
                "draft_count": len(rows),
                "contact_count": len(contacts),
                "contacts": [
                    {
                        "id": contact.id,
                        "contact_name": contact.contact_name,
                        "contact_email": contact.contact_email,
                        "contact_role": contact.contact_role,
                    }
                    for contact in contacts
                ],
                "drafts": [
                    {
                        "id": row.id,
                        "contact_id": row.contact_id,
                        "contact_name": row.contact.contact_name,
                        "contact_email": row.contact.contact_email,
                        "subject": row.final_subject,
                        "body": row.final_body,
                        "status": row.status,
                    }
                    for row in rows
                ],
            }
        )

    return JsonResponse({"status": "success", "data": data})


@api_view(["POST"])
def approve_outreach_view(request, outreach_id):
    """
    POST: Approve an email and automatically send it via email_service.
    Optionally accept edits to subject and body.
    """
    if request.method == "POST":
        try:
            outreach = Outreach.objects.get(
                id=outreach_id, status="drafted", campaign__user=request.user
            )
        except Outreach.DoesNotExist:
            return JsonResponse(
                {"error": "Outreach draft not found or already processed"}, status=404
            )

        try:
            data = json.loads(request.body) if request.body else {}
        except json.JSONDecodeError:
            data = {}

        # Update subject/body if provided
        if "edited_subject" in data:
            outreach.edited_subject = data["edited_subject"]
        if "edited_body" in data:
            outreach.edited_body = data["edited_body"]

        # Mark as approved
        outreach.status = "approved"
        outreach.approved_at = timezone.now()
        outreach.save()

        # Get the email content
        subject = outreach.edited_subject or outreach.email_subject
        body = outreach.edited_body or outreach.email_body

        # Send with the configured provider (test mode is applied there)
        def send_email_async():
            try:
                result = send_email_payload(
                    outreach.contact.contact_email, subject, body
                )

                if result.get("ok"):
                    outreach.status = "sent"
                    outreach.sent_at = timezone.now()
                    outreach.save(update_fields=["status", "sent_at", "updated_at"])
                    print(f"✓ Email sent to {outreach.contact.contact_email}")
                else:
                    outreach.status = "approved"  # Stay approved, retry later
                    outreach.save(update_fields=["status", "updated_at"])
                    print(f"⚠ Email send failed: {result.get('error')}")
            except Exception as e:
                outreach.status = "approved"  # Stay approved, retry later
                outreach.save(update_fields=["status", "updated_at"])
                print(f"❌ Email send error: {str(e)}")

        # Send email in background thread
        thread = threading.Thread(target=send_email_async, daemon=True)
        thread.start()

        return JsonResponse(
            {
                "status": "success",
                "message": f"Outreach {outreach_id} approved. Email being sent...",
                "email_to": outreach.contact.contact_email,
            }
        )

    return JsonResponse({"error": "Only POST allowed"}, status=405)


@api_view(["PATCH", "POST"])
def edit_outreach_view(request, outreach_id):
    """
    PATCH: Edit subject and body of a drafted outreach email.
    """
    if request.method not in ["PATCH", "POST"]:
        return JsonResponse({"error": "Only PATCH or POST allowed"}, status=405)

    try:
        outreach = Outreach.objects.get(
            id=outreach_id, status="drafted", campaign__user=request.user
        )
    except Outreach.DoesNotExist:
        return JsonResponse({"error": "Outreach draft not found"}, status=404)

    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON payload"}, status=400)

    if "edited_subject" in data:
        outreach.edited_subject = data["edited_subject"]
    if "edited_body" in data:
        outreach.edited_body = data["edited_body"]

    outreach.save(update_fields=["edited_subject", "edited_body", "updated_at"])

    return JsonResponse({"status": "success", "message": "Draft saved successfully"})


@api_view(["POST"])
def skip_outreach_view(request, outreach_id):
    """
    POST: Skip/Reject an email.
    """
    if request.method == "POST":
        try:
            outreach = Outreach.objects.get(
                id=outreach_id, status="drafted", campaign__user=request.user
            )
        except Outreach.DoesNotExist:
            return JsonResponse(
                {"error": "Outreach draft not found or already processed"}, status=404
            )

        outreach.status = "skipped"
        outreach.save()
        return JsonResponse(
            {"status": "success", "message": f"Outreach {outreach_id} skipped."}
        )

    return JsonResponse({"error": "Only POST allowed"}, status=405)


@api_view(["POST"])
def send_approved_outreach_view(request):
    """
    POST: Sends all approved outreach records that are not sent yet.
    """
    if request.method != "POST":
        return JsonResponse({"error": "Only POST allowed"}, status=405)

    approvals = Outreach.objects.filter(
        status="approved", campaign__user=request.user
    ).select_related(
        "contact", "company"
    )
    sent = 0
    failed = 0
    errors = []

    for outreach in approvals:
        result = send_approved_outreach(outreach)
        if result.get("ok"):
            outreach.status = "sent"
            outreach.sent_at = timezone.now()
            outreach.sendgrid_message_id = result.get("message_id")
            outreach.save(
                update_fields=["status", "sent_at", "sendgrid_message_id", "updated_at"]
            )
            sent += 1
        else:
            outreach.status = "failed"
            outreach.save(update_fields=["status", "updated_at"])
            failed += 1
            errors.append(
                {
                    "outreach_id": outreach.id,
                    "contact_email": outreach.contact.contact_email,
                    "error": result.get("error", "unknown_error"),
                }
            )

    return JsonResponse(
        {
            "status": "success",
            "sent": sent,
            "failed": failed,
            "errors": errors,
        }
    )


@api_view(["POST"])
def send_grouped_company_outreach_view(request):
    """
    POST: Group approved outreach by company, combine into one email, and send to all company contacts.
    """
    if request.method != "POST":
        return JsonResponse({"error": "Only POST allowed"}, status=405)

    result = send_grouped_company_outreach(request.user)
    status_code = 200 if result.get("status") == "success" else 500
    return JsonResponse(result, status=status_code)


@api_view(["POST"])
def bulk_approve_company_view(request, company_id):
    """
    Deprecated. Use send_bulk_outreach_view instead.
    """
    return JsonResponse({"error": "Deprecated. Use /api/agent/send-bulk/ instead."}, status=410)


@api_view(["POST"])
def send_bulk_outreach_view(request):
    """
    POST: Send all APPROVED emails across all companies (bulk sending).
    Executes asynchronously and returns immediately.
    """
    if request.method != "POST":
        return JsonResponse({"error": "Only POST allowed"}, status=405)

    try:
        data = json.loads(request.body) if request.body else {}
    except json.JSONDecodeError:
        data = {}

    # Get drafted bulk emails for the campaign
    campaign_id = data.get("campaign_id")
    if not campaign_id:
        return JsonResponse({"error": "campaign_id is required"}, status=400)

    drafted_emails = Outreach.objects.filter(
        status="drafted", email_type="bulk", campaign_id=campaign_id,
        campaign__user=request.user,
    ).select_related("contact", "company")

    if not drafted_emails.exists():
        return JsonResponse(
            {
                "status": "info",
                "message": "No approved emails waiting to be sent.",
                "sent": 0,
                "failed": 0,
            }
        )

    def process_and_send():
        sent = 0
        failed = 0
        errors = []

        for outreach in drafted_emails:
            try:
                result = send_email_payload(
                    outreach.contact.contact_email,
                    outreach.edited_subject or outreach.email_subject,
                    outreach.edited_body or outreach.email_body,
                )

                if result.get("ok"):
                    outreach.status = "sent"
                    outreach.sent_at = timezone.now()
                    outreach.save(update_fields=["status", "sent_at", "updated_at"])
                    sent += 1
                    
                    # Update Campaign stats if available
                    campaign = outreach.company.campaign
                    if campaign:
                        campaign.total_email_send = Outreach.objects.filter(
                            company__campaign=campaign, status="sent"
                        ).count()
                        campaign.save(update_fields=["total_email_send", "updated_at"])
                else:
                    failed += 1
                    errors.append(
                        {
                            "email": outreach.contact.contact_email,
                            "error": result.get("error", "unknown_error"),
                        }
                    )
            except Exception as e:
                failed += 1
                errors.append(
                    {"email": outreach.contact.contact_email, "error": str(e)}
                )

    # Send in background thread
    thread = threading.Thread(target=process_and_send, daemon=True)
    thread.start()

    return JsonResponse(
        {
            "status": "success",
            "message": f"Bulk sending {drafted_emails.count()} approved emails started.",
        }
    )
