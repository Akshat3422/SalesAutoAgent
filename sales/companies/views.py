from rest_framework import viewsets
from rest_framework.decorators import api_view
from rest_framework.response import Response
from .models import Company
from .serializers import CompanySerializer
from sales.outreach.models import Outreach


class CompanyViewSet(viewsets.ReadOnlyModelViewSet):
    # Read-only: companies are created by the pipeline, not through the API
    queryset = Company.objects.all()
    serializer_class = CompanySerializer

    def get_queryset(self):
        queryset = Company.objects.filter(
            campaign__user=self.request.user
        ).prefetch_related("contacts")
        campaign_id = self.request.query_params.get("campaign")
        if campaign_id:
            queryset = queryset.filter(campaign_id=campaign_id)
        return queryset


@api_view(["GET"])
def dashboard_stats_view(request):
    """
    Returns aggregate stats for the React/HTML dashboard.
    """
    companies = Company.objects.filter(campaign__user=request.user)
    outreach = Outreach.objects.filter(campaign__user=request.user)
    total_companies = companies.count()
    crawled_companies = companies.filter(crawl_status="done").count()
    drafted = outreach.filter(status="drafted").count()
    approved = outreach.filter(status="approved").count()
    sent = outreach.filter(status="sent").count()
    replies = outreach.filter(replied=True).count()

    return Response(
        {
            "leads_discovered": total_companies,
            "sites_crawled": crawled_companies,
            "emails_drafted": drafted,
            "emails_approved": approved,
            "emails_dispatched": sent,
            "replies_detected": replies,
        }
    )
