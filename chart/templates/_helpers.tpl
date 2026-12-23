{{- define "image" -}}
{{ .Values.image.repository }}:{{ required "image.tag is required" .Values.image.tag }}
{{- end }}

{{- define "labels" -}}
app.kubernetes.io/part-of: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{- define "database.env" -}}
- name: AWS_REGION
  value: us-east-1
- name: AWS_ENDPOINT_URL_DYNAMODB
  value: http://database:8000
# DynamoDB Local accepts any key.
- name: AWS_ACCESS_KEY_ID
  value: local
- name: AWS_SECRET_ACCESS_KEY
  value: local
- name: ORDERS_TABLE
  value: orders
- name: PRODUCTS_TABLE
  value: products
{{- end }}

{{- define "container.security" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities: { drop: [ALL] }
{{- end }}
