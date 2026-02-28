sudo mkdir -p /mnt/ssd1
sudo mkfs.ext4 -m 0 -F -E lazy_itable_init=0,lazy_journal_init=0 /dev/nvme1n1 
sudo mount -o discard,defaults /dev/nvme1n1 /mnt/ssd1
sudo chmod o+rwx /mnt/ssd1

sudo mkdir -p /mnt/ssd2
sudo mkfs.ext4 -m 0 -F -E lazy_itable_init=0,lazy_journal_init=0 /dev/nvme2n1 
sudo mount -o discard,defaults /dev/nvme2n1 /mnt/ssd2
sudo chmod o+rwx /mnt/ssd2

mkdir -p /mnt/ssd1/index_450
cd /mnt/ssd1/index_450
gcloud storage cp gs://tpadf_metadata_1/index_450/trigram.data .
gcloud storage cp gs://tpadf_metadata_1/index_450/fourgram.data .

mkdir -p /mnt/ssd2/index_450
cd /mnt/ssd2/index_450
gcloud storage cp gs://tpadf_metadata_1/index_450/*.bin .
gcloud storage cp gs://tpadf_metadata_1/index_450/*.starts .
gcloud storage cp gs://tpadf_metadata_1/index_450/*.offsets .
gcloud storage cp gs://tpadf_metadata_1/index_450/unigram.data .
gcloud storage cp gs://tpadf_metadata_1/index_450/bigram.data .
ln -s /mnt/ssd1/index_450/trigram.data .
ln -s /mnt/ssd1/index_450/fourgram.data .

mkdir -p /mnt/ssd1/maps_450
cd /mnt/ssd1/maps_450
gcloud storage cp gs://tpadf_metadata_1/maps_450/* .