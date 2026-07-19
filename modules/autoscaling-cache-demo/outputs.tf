output "alb_dns_name" {
  description = "Point a browser here — http://<this>/health, or shorten a URL against http://<this>/links"
  value       = aws_lb.this.dns_name
}

output "ecs_cluster_name" {
  value = aws_ecs_cluster.this.name
}

output "ecs_service_name" {
  value = aws_ecs_service.app.name
}

output "db_primary_endpoint" {
  description = "Write endpoint — connection string, not just address, since the app needs the port too"
  value       = aws_db_instance.primary.endpoint
}

output "db_replica_endpoint" {
  description = "Read endpoint — where the app's cache-miss reads land"
  value       = aws_db_instance.read_replica.endpoint
}

output "redis_endpoint" {
  value = "${aws_elasticache_cluster.this.cache_nodes[0].address}:6379"
}

output "cloudwatch_log_group" {
  value = aws_cloudwatch_log_group.app.name
}
