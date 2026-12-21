from django.views.debug import SafeExceptionReporterFilter


class OperationalExceptionReporterFilter(SafeExceptionReporterFilter):
    def is_active(self, request):
        # Keep decorated credentials redacted on local debug pages too.
        return True
