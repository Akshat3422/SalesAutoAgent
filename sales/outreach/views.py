from rest_framework import viewsets
from .models import Outreach
from .serializers import OutreachSerializer


class OutreachViewSet(viewsets.ReadOnlyModelViewSet):
    # Read-only: edits go through the approval endpoints in sales/agent/views.py
    queryset = Outreach.objects.all()
    serializer_class = OutreachSerializer

    def get_queryset(self):
        queryset = Outreach.objects.filter(campaign__user=self.request.user)
        campaign_id = self.request.query_params.get("campaign")
        if campaign_id:
            queryset = queryset.filter(campaign_id=campaign_id)
        return queryset
